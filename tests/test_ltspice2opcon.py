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


def convert(data, name='sample.net', output_name='sample.sp', previous=None):
    """data を .net として変換し、終了した process と .sp の文字列（なければ None）を返す。"""
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory, name)
        source.write_bytes(data)
        output = Path(directory, output_name)
        if previous is not None:
            output.write_bytes(previous)
        result = subprocess.run([sys.executable, '-B', str(SCRIPT)], cwd=directory, capture_output=True)
        assert source.read_bytes() == data, '入力が変わった'
        if previous is not None:
            return result, output.read_bytes()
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

    def assert_supply(self, lines, expected):
        result, output = convert('\n'.join(lines).encode('utf-8'))
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
        self.assertEqual(output, expected + '.subckt opamp inm inp out vdd vss \n.ends \n\n')

    def test_two_supplies(self):
        for second in ('V2 0 vss 1.8', 'V2 vss 0 -1.8', 'V2 0 VSS 1.8', 'V2 0 vss DC 1.8',
                       'V2 0 vss 1.8 Rser=0', 'V2 0 vss 1800m'):
            with self.subTest(second=second):
                self.assert_supply(['V1 vdd 0 1.8', second], '.param psvoltage=3.6V \n\n')

    def test_direct_supply(self):
        self.assert_supply(['V1 vdd vss 3.6'], '.param psvoltage=3.6V \n\n')

    def test_single_supply(self):
        self.assert_supply(['V1 vdd 0 1.8'], '.param psvoltage=1.8V \n\n')

    def test_lowercase_sources(self):
        self.assert_supply(['v1 vdd 0 1.8', 'v2 0 vss 1.8'], '.param psvoltage=3.6V \n\n')

    def test_consistent_supplies(self):
        self.assert_supply(['V1 0 VDD -1.1V', 'V2 vdd 0 1100mV', 'V3 vss 0 -2.2',
                            'V4 vss vdd -3.3', 'V5 vdd vb1 {bias}', 'V6 vss vb2 PULSE(0 1)'],
                           '.param psvoltage=3.3V \n\n')

    def test_supply_tokens(self):
        self.assert_supply(['V1\tVDD  0 dc 1.8V AC 1 90 Rser=0; comment', 'V2 0 vss 1800mV'],
                           '.param psvoltage=3.6V \n\n')
        self.assert_supply(['V1 vdd 0 12', 'V2 vdd vb1 {bias} ; 0 vss 1'],
                           '.param psvoltage=12.0V \n\n')
        for value in ('12000000000000000f', '12000000000000p', '12000000000n', '12000000u',
                      '12000000µ', '12000000μ', '12000M', '0.012K', '12e-6MeG', '12e-9G', '12e-12T'):
            with self.subTest(value=value):
                self.assert_supply(['V1 vdd 0 ' + value], '.param psvoltage=12.0V \n\n')

    def test_output_names(self):
        data = ('\n'.join(SUPPLY_LAST) + '\n').encode('utf-8')
        for name, output_name in (('input.net', 'input.sp'), ('input.NET', 'input.sp'),
                                  ('input.Net', 'input.sp'), ('a.net.v2.net', 'a.net.v2.sp')):
            with self.subTest(name=name):
                result, output = convert(data, name, output_name)
                self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))
                self.assertEqual(output, EXPECTED)

    def assert_rejected(self, lines, *causes, previous=None):
        result, output = convert('\n'.join(lines).encode('utf-8'), previous=previous)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output, previous)
        error = result.stderr.decode('utf-8', 'replace')
        self.assertIn('sample.net', error)
        for cause in causes:
            self.assertIn(cause, error)
        self.assertNotIn('Traceback', error)

    def test_invalid_supply_values(self):
        for value in ('{VDD}', 'PULSE(0 1 0 1n 1n 1u 2u)', 'SINE(0 1 1k)', '', 'DC',
                      '1.8 extra', '1.8mA', '1.8Vx', '1.8 AC', '1.8 Rser='):
            with self.subTest(value=value):
                line = ('V1 vdd 0 ' + value).rstrip()
                self.assert_rejected([line], line)

    def test_missing_vdd(self):
        self.assert_rejected(['R1 out 0 1k'], 'no vdd voltage source')
        self.assert_rejected(['V1 0 vss 1.8'], 'no vdd voltage source')

    def test_conflicting_supplies(self):
        positive = 'V1 vdd 0 1.8'
        negative = 'V2 0 vss 1.8'
        direct = 'V3 vdd vss 3.5'
        self.assert_rejected([positive, negative, direct], positive, negative, direct)
        other = 'V4 0 vdd -1.7'
        self.assert_rejected([positive, other], positive, other)

    def test_indirect_vss(self):
        indirect = 'V2 vss vb1 -0.9'
        self.assert_rejected(['V1 vdd 0 1.8', indirect, 'V3 vb1 0 -0.9'], indirect)

    def test_continued_supply(self):
        self.assert_rejected(['V1 vdd 0 1.8', '  + Rser=0'], 'V1 vdd 0 1.8', '+ Rser=0')

    def test_preserve_existing_output_on_error(self):
        line = 'V1 vdd 0 {VDD}'
        self.assert_rejected([line], line, previous=b'old output\r\n')


if __name__ == '__main__':
    unittest.main()
