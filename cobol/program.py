#!/usr/bin/env python3
"""
Re-implementation of the COBOL program BOOKFORUM in Python.
Performs the same file operations on ACCOUNTS.DAT, BOOKS.DAT, and TRANSACTIONS.DAT
based on input from src/INPUT.DAT.
"""

import os
from pathlib import Path

# Record formats (fixed-length, no separators)
# ACCOUNT: 4 + 20 + 10 = 34
# BOOK:    4 + 20 + 4  = 28
# TRANS:   4 + 10 + 4 + 4 = 22
# INPUT:   4 + 4 + 4 + 10 = 22

def read_fixed_records(path, record_size):
    """Read a sequential file into a list of fixed-size records (bytes or str)."""
    data = Path(path).read_bytes()
    records = []
    for i in range(0, len(data), record_size):
        rec = data[i:i+record_size]
        if len(rec) < record_size:
            # Pad short last record with spaces (common COBOL behavior for short files)
            rec = rec.ljust(record_size, b' ')
        records.append(rec)
    return records

def write_fixed_records(path, records):
    """Write list of fixed-size records back to file."""
    data = b''.join(records)
    Path(path).write_bytes(data)

def parse_account(rec):
    rec = rec.decode('ascii', errors='replace')
    return {
        'id': rec[0:4].strip(),
        'name': rec[4:24],
        'balance': int(rec[24:34].strip() or '0')
    }

def format_account(acc):
    return f"{acc['id']:<4}{acc['name']:<20}{acc['balance']:010d}".encode('ascii')

def parse_book(rec):
    rec = rec.decode('ascii', errors='replace')
    return {
        'id': rec[0:4].strip(),
        'title': rec[4:24],
        'owner': rec[24:28].strip()
    }

def format_book(book):
    return f"{book['id']:<4}{book['title']:<20}{book['owner']:<4}".encode('ascii')

def parse_trans(rec):
    rec = rec.decode('ascii', errors='replace')
    return {
        'book': rec[0:4].strip(),
        'amount': int(rec[4:14].strip() or '0'),
        'seller': rec[14:18].strip(),
        'buyer': rec[18:22].strip()
    }

def format_trans(t):
    return f"{t['book']:<4}{t['amount']:010d}{t['seller']:<4}{t['buyer']:<4}".encode('ascii')

def parse_input(rec):
    rec = rec.decode('ascii', errors='replace')
    # Amount may be short or space-padded
    amount_str = rec[12:22].strip()
    amount = int(amount_str) if amount_str.isdigit() else 0
    return {
        'buyer': rec[0:4].strip(),
        'seller': rec[4:8].strip(),
        'book': rec[8:12].strip(),
        'amount': amount
    }

def main():
    # Paths relative to cobol/ directory (as COBOL expects when run from there)
    base = Path(__file__).parent
    input_path = base / "src" / "INPUT.DAT"
    accounts_path = base / "data" / "ACCOUNTS.DAT"
    books_path = base / "data" / "BOOKS.DAT"
    trans_path = base / "data" / "TRANSACTIONS.DAT"

    if not input_path.exists() or input_path.stat().st_size == 0:
        print("Error: Input file is empty")
        return

    # Read input (one record)
    input_recs = read_fixed_records(input_path, 22)
    if not input_recs:
        print("Error: Input file is empty")
        return
    inp = parse_input(input_recs[0])

    buyer_id = inp['buyer']
    seller_id = inp['seller']
    book_id = inp['book']
    amount = inp['amount']

    # Validate
    accounts = [parse_account(r) for r in read_fixed_records(accounts_path, 34)]
    books = [parse_book(r) for r in read_fixed_records(books_path, 28)]

    buyer_found = any(a['id'] == buyer_id for a in accounts)
    seller_found = any(a['id'] == seller_id for a in accounts)
    book_found = False
    valid_owner = False
    for b in books:
        if b['id'] == book_id:
            book_found = True
            if b['owner'] == seller_id:
                valid_owner = True
            break

    if not (buyer_found and seller_found and book_found and valid_owner):
        print("Transaction failed due to validation errors")
        return

    # Process transaction
    # Update accounts
    for a in accounts:
        if a['id'] == buyer_id:
            a['balance'] -= amount
        if a['id'] == seller_id:
            a['balance'] += amount
    write_fixed_records(accounts_path, [format_account(a) for a in accounts])

    # Update book owner
    for b in books:
        if b['id'] == book_id:
            b['owner'] = buyer_id
            break
    write_fixed_records(books_path, [format_book(b) for b in books])

    # Append transaction
    new_trans = {
        'book': book_id,
        'amount': amount,
        'seller': seller_id,
        'buyer': buyer_id
    }
    trans_recs = read_fixed_records(trans_path, 22) if trans_path.exists() else []
    trans_recs.append(format_trans(new_trans))
    write_fixed_records(trans_path, trans_recs)

    print("Transaction completed successfully")

if __name__ == "__main__":
    main()
