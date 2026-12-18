import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from be_vat_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Belgian VAT number', 'Belgium VAT ID', 'Belgian BTW', 'Belgian TVA', 'Belgian enterprise number', 'BTW', 'TVA', 'ondernemingsnummer'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```python\nvalidate BTW\n```\n~~~\ncheck TVA\n~~~')), (False, False))
        self.assertEqual(claims('We validate VAT'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.be.vat\nstdnum.be.vat.validate(x)', 'import stdnum.be.vat as p\np.is_valid(x)', 'from stdnum.be import vat as p\np.validate(x)', 'from stdnum.be.vat import validate as v\nv(x)', 'validate_be_vat(x)', 'is_valid_be_vat(x)', 'check_be_vat(x)', 'verify_be_vat(x)', 'validate_belgian_vat(x)', 'validate_btw(x)', 'validate_tva(x)', 'validate_ondernemingsnummer(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.be.vat import validate\nvalidate = other\nvalidate(x)', 'from stdnum.be import vat as p\np = other\np.validate(x)', 'import stdnum.be.ssn\nstdnum.be.ssn.validate(x)', 'import stdnum.be.nn as p\np.check_be_vat(x)', 'from stdnum.be.bis import validate as validate_btw\nvalidate_btw(x)', 'import stdnum.be.eid as p\np.validate(x)', 'import stdnum.be.ogm_vcs as p\np.validate(x)', 'import stdnum.eu.vat as p\np.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Belgian VAT number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.be.vat import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'be_vat_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-be-vat-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Belgian VAT number.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.be.vat import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-be-vat-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'be_vat_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'be_vat_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.be import vat as m
        for name in ('validate', 'is_valid', 'compact', 'checksum'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('format', 'calc_check_digit', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_and_compact(self):
        from stdnum.be import vat as m
        for value in ('BE0477472701', '0477472701', 'BE 0477.472.701', '0477.472.701', 'be0477472701', '0477-472-701', '0477/472/701', '０４７７４７２７０１'):
            self.assertEqual(m.validate(value), '0477472701')
            self.assertTrue(m.is_valid(value))
        for value, expected in (('BE403019261', '0403019261'), ('(0)403019261', '0403019261'), ('BE 428759497', '0428759497')):
            self.assertEqual(m.validate(value), expected)
        for value, expected in (('abc', 'ABC'), ('BE', ''), ('', '')):
            self.assertEqual(m.compact(value), expected)
        self.assertEqual(m.checksum('0477472701'), 0)
        self.assertEqual(m.checksum('0477472702'), 1)

    def test_errors(self):
        from stdnum.be import vat as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum, InvalidComponent
        for exc, values in ((InvalidChecksum, ('BE0477472702', 'BE431150351', '047747270')), (InvalidLength, ('123', '10477472701', 'BE10477472701')), (InvalidFormat, ('', 'BE', '04774727A1', '0000000000', 'BE0000000000')), (InvalidComponent, ('2477472701', '2477472743'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
