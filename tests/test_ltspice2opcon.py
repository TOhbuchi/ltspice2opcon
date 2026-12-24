"""変換の結果を、手書きの期待値と照らす。

実行: python -m unittest discover -s tests
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'ltspice2opcon.py'

SUPPLY_LAST = ['* 回路', 'M1 out inp vss vss nch l=1u w=2u', 'C1 out inm 1p', 'R01 out 0 1k', 'C02 out 0 10p',
               '.tran 1m', 'V2 0 vss 1500m', 'V1 vdd 0 12']
ELEMENT_LAST = ['* 回路', 'V2 0 vss 1500m', 'V1 vdd 0 12', 'R01 out 0 1k', 'C02 out 0 10p', '.tran 1m',
                'M1 out inp vss vss nch l=1u w=2u', 'C1 out inm 1p']

EXPECTED = ('.param psvoltage=13.5V \n\n'
            '.subckt opamp inm inp out vdd vss \n'
            'M1 out inp vss vss nch l=1u w=2u\n'
            'C1 out inm 1p\n'
            '.ends \n\n')


def convert(data):
    """data を .net として変換し、終了した process と .sp の文字列（なければ None）を返す。"""
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory, 'sample.net')
        source.write_bytes(data)
        result = subprocess.run([sys.executable, '-B', str(SCRIPT)], cwd=directory, capture_output=True)
        assert source.read_bytes() == data, '入力が変わった'
        output = Path(directory, 'sample.sp')
        return result, output.read_text(encoding='cp932') if output.exists() else None


class ConvertTests(unittest.TestCase):
    def assert_converted(self, data):
        result, output = convert(data)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertEqual(output, EXPECTED)

    def test_line_endings_and_blank_lines(self):
        for order, lines in (('電源が最後', SUPPLY_LAST), ('残す素子が最後', ELEMENT_LAST)):
            for name, newline, tail in (('LF', '\n', '\n'), ('CRLF', '\r\n', '\r\n'), ('改行なし', '\n', ''),
                                        ('CRLF で末尾の改行なし', '\r\n', ''), ('末尾に空行', '\n', '\n\n'),
                                        ('途中にも空行', '\n\n', '\n')):
                with self.subTest(order=order, newline=name):
                    self.assert_converted((newline.join(lines) + tail).encode('utf-8'))

    def test_encodings(self):
        for encoding in ('utf-8', 'utf-8-sig', 'utf-16', 'utf-16-le', 'cp932'):
            for tail in ('\n', ''):
                with self.subTest(encoding=encoding, tail=tail):
                    self.assert_converted(('\n'.join(SUPPLY_LAST) + tail).encode(encoding))

    def test_unreadable_supply_makes_no_output(self):
        result, output = convert(b'M1 out inp vss vss nch\nV1 vdd 0 {VDD}\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(output)


if __name__ == '__main__':
    unittest.main()
