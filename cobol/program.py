#!/usr/bin/env python3
"""
Re-implementation of the COBOL program BOOKFORUM.
Reads one transaction from src/INPUT.DAT and, if valid, updates
data/ACCOUNTS.DAT, data/BOOKS.DAT and appends to data/TRANSACTIONS.DAT.
"""

import os
import sys

# Record layouts (fixed width, no separators)
# ACCOUNT: 4 + 20 + 10 = 34
# BOOK:    4 + 20 + 4  = 28
# TRANS:   4 + 10 + 4 + 4 = 22
# INPUT:   4 + 4 + 4 + 10 = 22

ACCOUNT_REC_LEN = 34
BOOK_REC_LEN = 28
TRANS_REC_LEN = 22
INPUT_REC_LEN = 22

def read_fixed_records(path, rec_len):
    """Read all fixed-length records from a file, padding the last if short."""
    if not os.path.exists(path):
        return []
    with open(path, "rb") as f:
        data = f.read()
    records = []
    for i in range(0, len(data), rec_len):
        chunk = data[i:i + rec_len]
        if len(chunk) < rec_len:
            # Pad with spaces (COBOL typical for short records)
            chunk = chunk + b" " * (rec_len - len(chunk))
        records.append(chunk)
    return records

def write_fixed_records(path, records):
    with open(path, "wb") as f:
        for rec in records:
            f.write(rec)

def parse_input(path):
    records = read_fixed_records(path, INPUT_REC_LEN)
    if not records:
        print("Error: Input file is empty")
        sys.exit(1)
    rec = records[0]
    buyer = rec[0:4].decode("ascii", errors="replace").rstrip()
    seller = rec[4:8].decode("ascii", errors="replace").rstrip()
    book = rec[8:12].decode("ascii", errors="replace").rstrip()
    amount_str = rec[12:22].decode("ascii", errors="replace").strip()
    try:
        amount = int(amount_str) if amount_str else 0
    except ValueError:
        amount = 0
    return buyer, seller, book, amount

def validate(accounts_path, books_path, buyer, seller, book):
    buyer_found = False
    seller_found = False
    book_found = False
    valid_owner = False

    for rec in read_fixed_records(accounts_path, ACCOUNT_REC_LEN):
        acc_id = rec[0:4].decode("ascii", errors="replace").rstrip()
        if acc_id == buyer:
            buyer_found = True
        if acc_id == seller:
            seller_found = True

    for rec in read_fixed_records(books_path, BOOK_REC_LEN):
        book_id = rec[0:4].decode("ascii", errors="replace").rstrip()
        owner = rec[24:28].decode("ascii", errors="replace").rstrip()
        if book_id == book:
            book_found = True
            if owner == seller:
                valid_owner = True

    print(" ")  # COBOL DISPLAY " "
    return buyer_found and seller_found and book_found and valid_owner

def process_transaction(accounts_path, books_path, trans_path, buyer, seller, book, amount):
    # Update accounts
    accounts = read_fixed_records(accounts_path, ACCOUNT_REC_LEN)
    new_accounts = []
    for rec in accounts:
        acc_id = rec[0:4].decode("ascii", errors="replace").rstrip()
        name = rec[4:24]
        bal_str = rec[24:34].decode("ascii", errors="replace").strip()
        try:
            bal = int(bal_str) if bal_str else 0
        except ValueError:
            bal = 0
        if acc_id == buyer:
            bal = max(0, bal - amount)  # PIC 9 is unsigned; clamp at 0 to be safe
        if acc_id == seller:
            bal = bal + amount
        # Rebuild record, balance zero-padded to 10
        new_bal = f"{bal:010d}".encode("ascii")
        new_rec = rec[0:4] + name + new_bal
        new_accounts.append(new_rec)
    write_fixed_records(accounts_path, new_accounts)

    # Update book owner
    books = read_fixed_records(books_path, BOOK_REC_LEN)
    new_books = []
    for rec in books:
        book_id = rec[0:4].decode("ascii", errors="replace").rstrip()
        title = rec[4:24]
        owner = rec[24:28]
        if book_id == book:
            owner = buyer.ljust(4).encode("ascii")[:4]
        new_rec = rec[0:4] + title + owner
        new_books.append(new_rec)
    write_fixed_records(books_path, new_books)

    # Append transaction
    # TRANS-BOOK (4) TRANS-AMOUNT (10) TRANS-SELLER (4) TRANS-BUYER (4)
    amount_str = f"{amount:010d}".encode("ascii")
    trans_rec = (
        book.ljust(4).encode("ascii")[:4] +
        amount_str +
        seller.ljust(4).encode("ascii")[:4] +
        buyer.ljust(4).encode("ascii")[:4]
    )
    # Append (EXTEND)
    with open(trans_path, "ab") as f:
        f.write(trans_rec)

    print("Transaction completed successfully")

def main():
    # Assume we are run from the cobol/ directory
    base = os.path.dirname(os.path.abspath(__file__))
    # If script is in cobol/, data and src are relative
    # The COBOL is run from cobol/, files relative to that
    input_path = os.path.join(base, "src", "INPUT.DAT")
    accounts_path = os.path.join(base, "data", "ACCOUNTS.DAT")
    books_path = os.path.join(base, "data", "BOOKS.DAT")
    trans_path = os.path.join(base, "data", "TRANSACTIONS.DAT")

    # Fallback if run from elsewhere
    if not os.path.exists(input_path):
        # Try relative to cwd
        input_path = "src/INPUT.DAT"
        accounts_path = "data/ACCOUNTS.DAT"
        books_path = "data/BOOKS.DAT"
        trans_path = "data/TRANSACTIONS.DAT"

    buyer, seller, book, amount = parse_input(input_path)

    if validate(accounts_path, books_path, buyer, seller, book):
        process_transaction(accounts_path, books_path, trans_path, buyer, seller, book, amount)
    else:
        print("Transaction failed due to validation errors")

if __name__ == "__main__":
    main()
