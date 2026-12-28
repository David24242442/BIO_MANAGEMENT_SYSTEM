import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.exceptions import InvalidTag

from app.core.crypto import decrypt_bytes, decrypt_secret_str, encrypt_bytes, encrypt_secret_str
from app.core.security import (
    TokenValidationError,
    UserRole,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.usb_dat_parser import parse_zk_attlog_text


class Phase1CoreVerificationTests(unittest.TestCase):
    def test_aes256_gcm_biometric_template_and_commkey_encryption(self) -> None:
        raw_template = b"ZKTECO_VX10_FP_TEMPLATE_" + os.urandom(256)
        encrypted = encrypt_bytes(raw_template)
        self.assertNotEqual(encrypted, raw_template)
        self.assertEqual(decrypt_bytes(encrypted), raw_template)

        # Flip one bit in GCM tag/ciphertext -> must reject tampered biometric template
        tampered = bytearray(encrypted)
        tampered[-1] ^= 0xFF
        with self.assertRaises(InvalidTag):
            decrypt_bytes(bytes(tampered))

        enc_key = encrypt_secret_str("849201")
        self.assertNotEqual(enc_key, "849201")
        self.assertEqual(decrypt_secret_str(enc_key), "849201")

    def test_scrypt_password_hashing_and_jwt_rbac_tokens(self) -> None:
        pw_hash = hash_password("StrongOfficeAdmin@2026!")
        self.assertTrue(verify_password("StrongOfficeAdmin@2026!", pw_hash))
        self.assertFalse(verify_password("WrongPassword!", pw_hash))

        token = create_access_token(
            subject="user-uuid-001",
            role=UserRole.HR_ADMIN.value,
            extra={"branch_id": "branch-accra-hq"},
        )
        claims = decode_access_token(token)
        self.assertEqual(claims["sub"], "user-uuid-001")
        self.assertEqual(claims["role"], "HR_ADMIN")
        self.assertEqual(claims["branch_id"], "branch-accra-hq")

        # Expired token must fail validation
        expired_token = create_access_token(subject="user-uuid-001", role="HR_ADMIN", expires_delta_minutes=-5)
        with self.assertRaises(TokenValidationError):
            decode_access_token(expired_token)

    def test_zkteco_usb_attlog_dat_and_adms_parser_plus_simulator(self) -> None:
        raw_dat = (
            "\ufeff# ZKTeco K40 Pro Export\n"
            "1001\t2026-12-26 08:04:11\t0\t1\t0\t0\n"
            "  1002   2026-12-26 17:19:45   1   1   0   0  \n"
        )
        punches = parse_zk_attlog_text(raw_dat)
        self.assertEqual(len(punches), 2)
        self.assertEqual(punches[0].biometric_pin, 1001)
        self.assertEqual(punches[0].punch_state, 0)
        self.assertEqual(punches[0].verify_mode, 1)
        self.assertEqual(punches[1].biometric_pin, 1002)
        self.assertEqual(punches[1].punch_state, 1)

        with self.assertRaises(ValueError):
            parse_zk_attlog_text("ABC_BAD_PIN\t2026-12-26 08:00:00\t0\t1")

        # Verify zero-dependency ZKTeco simulator generates authentic SSR_AttLog.dat files
        repo_root = Path(__file__).resolve().parents[2]
        sim_script = repo_root / "scripts" / "zk_simulator.py"
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "SSR_AttLog.dat"
            subprocess.run(
                [
                    sys.executable,
                    str(sim_script),
                    "generate-dat",
                    "--out",
                    str(out_file),
                    "--pins",
                    "1042",
                    "1043",
                    "--date",
                    "2026-12-26",
                ],
                check=True,
                capture_output=True,
            )
            generated = parse_zk_attlog_text(out_file.read_text(encoding="utf-8"))
            self.assertEqual(len(generated), 4)
            self.assertEqual({p.biometric_pin for p in generated}, {1042, 1043})


if __name__ == "__main__":
    unittest.main()
