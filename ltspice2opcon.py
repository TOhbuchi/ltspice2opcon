# ltspice2opcon
#
# Copyright (c) 2024 Ohbuchi Takeshi
#
# This software is released under the MIT License.
# http://opensource.org/licenses/mit-license.php
#
###
# LTspiceで回路作成し、実行した後にできる".net"ファイルを編集して、
# オペアンプコンテストに提出するサブサーキット".sp"ファイルを作成するするプログラム。
# 注1：LTspiceではinp,inm,vdd,vss,outのコネクタを付けること。
# 注2：負荷抵抗など削除する素子は"R01"や"C01"のように素子名の2文字目を"0"とすること。
###

import glob
import io
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path


# LTspice が ASCII の文字と同じ意味で読む文字（U+00B5、U+03BC、U+2212）
TO_ASCII = str.maketrans({'\u00b5': 'u', '\u03bc': 'u', '\u2212': '-'})


def read_netlist(input_file):
    with open(input_file, 'rb') as read_file:
        data = read_file.read()

    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = data.decode('utf-16')
    elif b'\x00' in data:
        text = data.decode('utf_16le')
    else:
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            # cp1252 の µ（0xB5）は、cp932 では半角の「ｵ」になる
            text = re.sub('(?<=[0-9])\uff75', 'u', data.decode('cp932'))
    return text.translate(TO_ASCII)


SCALE = {'': 0, 'f': -15, 'p': -12, 'n': -9, 'u': -6, 'm': -3,
         'k': 3, 'meg': 6, 'g': 9, 't': 12}
NUMBER = r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?'
SUFFIX = r'meg|[fpnumkgt]?'
VALUE = rf'({NUMBER})({SUFFIX})v?'
RSER = rf' rser={VALUE}'
AC = rf' ac {VALUE}(?: {VALUE})?'


def read_voltage(words):
    """DC の値を読み、Rser と AC の指定は書式だけ確認する。"""
    text = ' '.join(words).lower()
    match = re.fullmatch(rf'(?:dc )?{VALUE}(?:(?:{RSER})?(?:{AC})?|{AC}{RSER})', text)
    if not match:
        raise ValueError
    number, suffix = match.group(1, 2)
    return Decimal(number).scaleb(SCALE[suffix])


def supply_voltage(lines):
    # 各電圧を vdd - 0、vss - 0、vdd - vss の向きにそろえる。
    positive = ('vdd', '0')
    negative = ('vss', '0')
    direct = ('vdd', 'vss')
    pairs = {positive, negative, direct}
    voltages = {}
    sources = {}
    indirect = {}
    for index, line in enumerate(lines):
        words = line.partition(';')[0].split()
        if not words or not words[0].startswith(('V', 'v')):
            continue
        if len(words) < 3:
            raise ValueError(line.rstrip())
        pair = (words[1].lower(), words[2].lower())
        if pair not in pairs and pair[::-1] not in pairs:
            for node in pair:
                if node in ('vdd', 'vss'):
                    indirect[node] = line.rstrip()
            continue
        if index + 1 < len(lines) and lines[index + 1].lstrip().startswith('+'):
            raise ValueError('continued voltage source:\n' + line.rstrip() + '\n' + lines[index + 1].rstrip())
        try:
            value = read_voltage(words[3:])
        except (ValueError, InvalidOperation):
            raise ValueError('invalid voltage: ' + line.rstrip()) from None
        if pair not in pairs:
            pair = pair[::-1]
            value = -value
        if pair in voltages and voltages[pair] != value:
            raise ValueError('conflicting voltages:\n' + sources[pair] + '\n' + line.rstrip())
        voltages[pair] = value
        sources[pair] = line.rstrip()

    if direct in voltages:
        voltage = voltages[direct]
        if positive in voltages and negative in voltages and voltages[positive] - voltages[negative] != voltage:
            raise ValueError('conflicting voltages:\n' + '\n'.join(sources.values()))
    else:
        if positive not in voltages:
            raise ValueError('no vdd voltage source ' + indirect.get('vdd', ''))
        if negative not in voltages and 'vss' in indirect:
            raise ValueError('unknown vss voltage: ' + indirect['vss'])
        voltage = voltages[positive] - voltages.get(negative, 0)
    return float(voltage)


fname = glob.glob('*.[nN][eE][tT]')  # ”.net”ファイル名を取得
str_search_del = ('V', 'v', '*', ';', '.')  # 電源、コメントアウト、オプション、出力などを削除する行を探すためのシンボル
str_search_CR = '0'  # 負荷抵抗など削除する素子を探すためのシンボル。C01やR01等二文字目を0にすること。

# データのあるファイルを読み込む #
for num_file, input_file in enumerate(fname):
    with io.StringIO(read_netlist(input_file), newline=None) as read_file:
        # 空行を除き、最終行に改行がなくてもほかの行と同じ形にそろえる
        read_str = [line.rstrip('\n') + '\n' for line in read_file if line.strip()]

    # 電源電圧を計算
    try:
        V = supply_voltage(read_str)
    except ValueError as error:
        sys.exit(f'{input_file}: {error}')

    # ファイル書き込み用リストを作成し電源電圧とサブサーキット宣言で初期化
    write_str = ['.param psvoltage=' + str(V) + 'V \n\n', '.subckt opamp inm inp out vdd vss \n']

    for number, line in enumerate(read_str):
        if line[1] == str_search_CR or line.startswith(str_search_del):
            pass  # 不要な行を削除
        else:
            write_str.append(line)

    write_str.append('.ends \n\n')  # サブサーキットの終了宣言をリストに追加

    # 書けない文字があれば、”.sp”ファイルを開く前に止める
    for line in write_str:
        try:
            line.encode('cp932')
        except UnicodeEncodeError as error:
            sys.exit(f'{input_file}: cannot write U+{ord(line[error.start]):04X} to .sp: {line.rstrip()}')

    write_file = open(Path(input_file).with_suffix('.sp'), 'w', encoding='cp932')  # ”.sp”ファイルを書き込みで開く
    write_file.writelines(write_str)  # ”.sp”ファイルにリストを書き込み
    write_file.flush()
    write_file.close()
