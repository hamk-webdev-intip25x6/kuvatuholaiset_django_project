#!/usr/bin/env python3
"""
Pure-Python compiler for GNU gettext .po message catalogs into binary .mo files.

Avoids requiring external GNU gettext binaries (`msgfmt`) on Windows development
environments while producing standard GNU .mo files loaded natively by Django
and Python's `gettext.GNUTranslations`.
"""

import ast
import os
import pathlib
import struct


def _unescape_po_literal(quoted: str) -> str:
    """Safely evaluate a double-quoted PO string token using Python string literal rules."""
    return ast.literal_eval(quoted)


def parse_po_file(po_path: pathlib.Path):
    """Parse singular, plural, and header entries from a UTF-8 .po file."""
    messages = {}
    msgid = None
    msgid_plural = None
    msgstr = None
    msgstr_plural = {}
    section = None
    fuzzy = False

    def commit():
        nonlocal msgid, msgid_plural, msgstr, msgstr_plural, section, fuzzy
        if msgid is not None and not fuzzy:
            if msgid_plural is not None:
                key = msgid + '\x00' + msgid_plural
                forms = [msgstr_plural.get(i, '') for i in sorted(msgstr_plural.keys())]
                if any(forms) or key == '':
                    messages[key] = '\x00'.join(forms)
            elif msgstr is not None and (msgstr != '' or msgid == ''):
                messages[msgid] = msgstr
        msgid = None
        msgid_plural = None
        msgstr = None
        msgstr_plural = {}
        section = None
        fuzzy = False

    for raw_line in po_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line:
            commit()
            continue
        if line.startswith('#'):
            if line.startswith('#,') and 'fuzzy' in line:
                fuzzy = True
            continue
        if line.startswith('msgid_plural '):
            msgid_plural = _unescape_po_literal(line[len('msgid_plural '):].strip())
            section = ('plural_id',)
        elif line.startswith('msgid '):
            commit()
            msgid = _unescape_po_literal(line[len('msgid '):].strip())
            section = ('id',)
        elif line.startswith('msgstr['):
            idx_end = line.index(']')
            idx = int(line[len('msgstr['):idx_end])
            val = _unescape_po_literal(line[idx_end + 1:].strip())
            msgstr_plural[idx] = val
            section = ('plural_str', idx)
        elif line.startswith('msgstr '):
            msgstr = _unescape_po_literal(line[len('msgstr '):].strip())
            section = ('str',)
        elif line.startswith('"') and line.endswith('"') and section is not None:
            fragment = _unescape_po_literal(line)
            kind = section[0]
            if kind == 'id':
                msgid += fragment
            elif kind == 'plural_id':
                msgid_plural += fragment
            elif kind == 'str':
                msgstr += fragment
            elif kind == 'plural_str':
                idx = section[1]
                msgstr_plural[idx] = msgstr_plural.get(idx, '') + fragment

    commit()
    return messages


def write_mo_file(messages: dict, mo_path: pathlib.Path):
    """Serialize parsed gettext entries to GNU .mo binary format (little-endian)."""
    keys = sorted(messages.keys(), key=lambda k: k.encode('utf-8'))
    encoded_ids = [k.encode('utf-8') for k in keys]
    encoded_strs = [messages[k].encode('utf-8') for k in keys]

    count = len(keys)
    header_size = 7 * 4
    orig_table_offset = header_size
    trans_table_offset = orig_table_offset + count * 8
    hash_table_offset = trans_table_offset + count * 8
    strings_offset = hash_table_offset

    ids_blob = bytearray()
    strs_blob = bytearray()
    orig_entries = []
    trans_entries = []

    current_id_offset = strings_offset
    for b in encoded_ids:
        orig_entries.append((len(b), current_id_offset))
        ids_blob.extend(b + b'\x00')
        current_id_offset += len(b) + 1

    current_str_offset = current_id_offset
    for b in encoded_strs:
        trans_entries.append((len(b), current_str_offset))
        strs_blob.extend(b + b'\x00')
        current_str_offset += len(b) + 1

    header = struct.pack(
        '<7I',
        0x950412DE,
        0,
        count,
        orig_table_offset,
        trans_table_offset,
        0,
        hash_table_offset,
    )

    out = bytearray(header)
    for length, offset in orig_entries:
        out.extend(struct.pack('<2I', length, offset))
    for length, offset in trans_entries:
        out.extend(struct.pack('<2I', length, offset))
    out.extend(ids_blob)
    out.extend(strs_blob)

    mo_path.parent.mkdir(parents=True, exist_ok=True)
    mo_path.write_bytes(bytes(out))


def compile_all(locale_root: pathlib.Path = None):
    if locale_root is None:
        locale_root = pathlib.Path(__file__).resolve().parent / 'locale'
    compiled = []
    for po_path in sorted(locale_root.glob('*/LC_MESSAGES/*.po')):
        messages = parse_po_file(po_path)
        mo_path = po_path.with_suffix('.mo')
        write_mo_file(messages, mo_path)
        compiled.append((po_path, mo_path, len(messages)))
    return compiled


if __name__ == '__main__':
    results = compile_all()
    for po_path, mo_path, count in results:
        print(f"Compiled {po_path} -> {mo_path} ({count} entries)")
