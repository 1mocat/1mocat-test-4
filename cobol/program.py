#!/usr/bin/env python3
"""Reimplementation of src/program.cbl for GnuCOBOL 3.

Run from the cobol/ directory, the same place the COBOL program is run.
Reads src/INPUT.DAT and updates data/ACCOUNTS.DAT, data/BOOKS.DAT, and
data/TRANSACTIONS.DAT using the same fixed-width sequential layout.
"""

import sys
from pathlib import Path

ACC_LEN = 34
BOOK_LEN = 28
TRANS_LEN = 22
IN_LEN = 22

ASSIGN_INPUT = "src/INPUT.DAT"
ASSIGN_ACCOUNTS = "data/ACCOUNTS.DAT"
ASSIGN_BOOKS = "data/BOOKS.DAT"
ASSIGN_TRANSACTIONS = "data/TRANSACTIONS.DAT"

UINT64 = (1 << 64) - 1

# Files opened during this run. Flushed if a GnuCOBOL file-status abort fires
# after some in-place rewrites have already succeeded.
_OPEN = []


class CobolAbort(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _prefix(assign):
    return assign.split("/", 1)[0]


def _missing_message(select, assign):
    return (
        "libcob: error: file does not exist (status = 35) "
        "for file %s ('%s' => %s)\n" % (select, _prefix(assign), assign)
    )


def _rewrite_message(select, assign):
    return (
        "libcob: error: READ must be executed first (status = 43) "
        "for file %s ('%s' => %s)\n"
        "libcob: warning: implicit CLOSE of %s ('%s')\n"
        % (select, _prefix(assign), assign, select, assign)
    )


def _implicit_close_message(select, assign):
    return "libcob: warning: implicit CLOSE of %s ('%s')\n" % (select, assign)


class SeqFile:
    """Fixed-length ORGANIZATION SEQUENTIAL file, GnuCOBOL 3 behavior.

    Records are concatenated with no headers and no delimiters. The record
    area starts as NUL bytes and is not cleared between reads, so a short
    record overwrites only the bytes present on disk. REWRITE of a short
    record, or a second REWRITE without another READ, is status 43.
    """

    def __init__(self, assign, select, rec_len):
        self.assign = assign
        self.select = select
        self.rec_len = rec_len
        self.path = Path(assign)
        if not self.path.is_file():
            raise CobolAbort(_missing_message(select, assign))
        self.data = bytearray(self.path.read_bytes())
        self.pos = 0
        # FD record area. Starts as NUL and is not cleared between reads:
        # a short record overwrites only the bytes that were present.
        self.buffer = bytearray(rec_len)
        # (offset, on-disk length) of the record just read, or None.
        self.current = None
        self.dirty = False
        _OPEN.append(self)

    def read(self):
        if self.pos >= len(self.data):
            self.current = None
            return None
        available = len(self.data) - self.pos
        n = self.rec_len if available >= self.rec_len else available
        self.buffer[:n] = self.data[self.pos : self.pos + n]
        self.current = (self.pos, n)
        self.pos += n
        return self.buffer

    def rewrite(self):
        if self.current is None:
            raise CobolAbort(_rewrite_message(self.select, self.assign))
        offset, n = self.current
        # A short read does not leave a record current for REWRITE.
        if n != self.rec_len:
            self.current = None
            raise CobolAbort(_rewrite_message(self.select, self.assign))
        self.data[offset : offset + self.rec_len] = self.buffer
        self.dirty = True
        # GnuCOBOL requires a new READ before another REWRITE.
        self.current = None

    def append(self, record):
        self.data += record
        self.dirty = True

    def save(self):
        if self.dirty:
            self.path.write_bytes(self.data)
            self.dirty = False


def move_display(src, src_scale, dst_size, dst_scale):
    """GnuCOBOL store_common_region for unsigned DISPLAY numerics.

    Decimal points are aligned. Space and NUL become '0'; every other
    byte is copied unchanged. Positions that are not covered are '0'.
    """
    lf1 = -src_scale
    lf2 = -dst_scale
    hf1 = len(src) + lf1
    hf2 = dst_size + lf2
    lcf = lf1 if lf1 > lf2 else lf2
    gcf = hf1 if hf1 < hf2 else hf2
    dest = bytearray(b"0" * dst_size)
    if gcf > lcf:
        csize = gcf - lcf
        p = hf1 - gcf
        q = hf2 - gcf
        for i in range(csize):
            byte = src[p + i]
            dest[q + i] = 0x30 if byte in (0x20, 0x00) else byte
    return bytes(dest)


def display_value(data):
    """Return the significand of an unsigned DISPLAY field.

    With the field's scale, the value is significand / 10**scale.
    Leading 0xFF is +10**len and leading 0x00 is -10**len. Other bytes
    accumulate as ``byte - ord('0')`` in wrapping 64-bit arithmetic, after
    skipping leading bytes whose low nibble is zero.
    """
    if not data:
        return 0
    if data[0] == 255:
        return 10 ** len(data)
    if data[0] == 0:
        return -(10 ** len(data))

    size = len(data)
    i = 0
    while size > 1 and (data[i] & 0x0F) == 0:
        size -= 1
        i += 1
    n = 0
    for b in data[i : i + size]:
        n = (n * 10 + (b - 48)) & UINT64
    return n


def store_unsigned(significand, scale, width):
    """Shift to scale 0 (toward zero), take the absolute value, keep low digits."""
    if scale > 0:
        div = 10 ** scale
        if significand >= 0:
            significand //= div
        else:
            significand = -((-significand) // div)
    elif scale < 0:
        significand *= 10 ** (-scale)
    if significand < 0:
        significand = -significand
    text = str(significand)
    if len(text) > width:
        text = text[-width:]
    else:
        text = text.zfill(width)
    return text.encode("ascii")


def _align(sig_a, scale_a, sig_b, scale_b):
    if scale_a < scale_b:
        sig_a *= 10 ** (scale_b - scale_a)
        scale = scale_b
    elif scale_b < scale_a:
        sig_b *= 10 ** (scale_a - scale_b)
        scale = scale_a
    else:
        scale = scale_a
    return sig_a, sig_b, scale


def apply_amount(balance, amount_sig, amount_scale, op):
    bal_sig = display_value(balance)
    bal_sig, amount_sig, scale = _align(bal_sig, 0, amount_sig, amount_scale)
    if op == "sub":
        result = bal_sig - amount_sig
    else:
        result = bal_sig + amount_sig
    return store_unsigned(result, scale, len(balance))


def _flush_all():
    for handle in _OPEN:
        handle.save()


def _abort(message):
    _flush_all()
    sys.stderr.buffer.write(message.encode("ascii"))
    raise SystemExit(1)


def _read_input():
    try:
        handle = SeqFile(ASSIGN_INPUT, "INPUT-FILE", IN_LEN)
    except CobolAbort as exc:
        _abort(exc.message)
    record = handle.read()
    if record is None:
        sys.stdout.buffer.write(b"Error: Input file is empty\n")
        sys.stderr.buffer.write(
            _implicit_close_message("INPUT-FILE", ASSIGN_INPUT).encode("ascii")
        )
        raise SystemExit(0)
    return record


def _validate(buyer, seller, book):
    buyer_found = False
    seller_found = False
    book_found = False
    valid_owner = False
    try:
        accounts = SeqFile(ASSIGN_ACCOUNTS, "ACCOUNTS-FILE", ACC_LEN)
    except CobolAbort as exc:
        _abort(exc.message)
    while True:
        record = accounts.read()
        if record is None:
            break
        if record[0:4] == buyer:
            buyer_found = True
        if record[0:4] == seller:
            seller_found = True
    try:
        books = SeqFile(ASSIGN_BOOKS, "BOOKS-FILE", BOOK_LEN)
    except CobolAbort as exc:
        _abort(exc.message)
    while True:
        record = books.read()
        if record is None:
            break
        if record[0:4] == book:
            book_found = True
            if record[24:28] == seller:
                valid_owner = True
    sys.stdout.buffer.write(b" \n")
    return buyer_found and seller_found and book_found and valid_owner


def _process(buyer, seller, book, amount_sig, amount_scale, ws_amount):
    try:
        accounts = SeqFile(ASSIGN_ACCOUNTS, "ACCOUNTS-FILE", ACC_LEN)
    except CobolAbort as exc:
        _abort(exc.message)
    try:
        while True:
            record = accounts.read()
            if record is None:
                break
            if record[0:4] == buyer:
                record[24:34] = apply_amount(
                    bytes(record[24:34]), amount_sig, amount_scale, "sub"
                )
                accounts.rewrite()
            if record[0:4] == seller:
                # Same record area: a buyer hit above already changed it.
                record[24:34] = apply_amount(
                    bytes(record[24:34]), amount_sig, amount_scale, "add"
                )
                accounts.rewrite()
    except CobolAbort as exc:
        _abort(exc.message)
    accounts.save()

    try:
        books = SeqFile(ASSIGN_BOOKS, "BOOKS-FILE", BOOK_LEN)
    except CobolAbort as exc:
        _abort(exc.message)
    try:
        while True:
            record = books.read()
            if record is None:
                break
            if record[0:4] == book:
                record[24:28] = buyer
                books.rewrite()
    except CobolAbort as exc:
        _abort(exc.message)
    books.save()

    try:
        transactions = SeqFile(ASSIGN_TRANSACTIONS, "TRANSACTIONS-FILE", TRANS_LEN)
    except CobolAbort as exc:
        _abort(exc.message)
    amount = move_display(ws_amount, 2, 10, 0)
    transactions.append(book + amount + seller + buyer)
    transactions.save()
    sys.stdout.buffer.write(b"Transaction completed successfully\n")


def main():
    record = _read_input()
    buyer = record[0:4]
    seller = record[4:8]
    book = record[8:12]
    amount = record[12:22]
    ws_amount = move_display(amount, 0, 12, 2)
    amount_sig = display_value(ws_amount)
    if not _validate(buyer, seller, book):
        sys.stdout.buffer.write(b"Transaction failed due to validation errors\n")
        return
    _process(buyer, seller, book, amount_sig, 2, ws_amount)


if __name__ == "__main__":
    main()
