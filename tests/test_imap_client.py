"""imap_client birim testleri: python -m unittest discover tests"""
import sys
import unittest
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import imap_client  # noqa: E402
from imap_client import MailOptions, extract_code, message_text, _parse  # noqa: E402


def opts(**cfg) -> MailOptions:
    return MailOptions.from_config(cfg)


def build(subject: str, plain: str = None, html: str = None, sender: str = "noreply@example.com",
          cte: str = None) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    msg["Date"] = "Tue, 06 Oct 2026 14:32:07 +0300"
    if plain is not None:
        msg.set_content(plain, cte=cte) if cte else msg.set_content(plain)
    if html is not None:
        if plain is None:
            msg.set_content(html, subtype="html", cte=cte) if cte else msg.set_content(html, subtype="html")
        else:
            msg.add_alternative(html, subtype="html")
    return msg.as_bytes()


def code_of(raw: bytes, o: MailOptions = None):
    msg = _parse(raw)
    found = extract_code(str(msg["Subject"] or ""), message_text(msg), o or opts())
    return found.code if found else None


class ExtractCodeTests(unittest.TestCase):
    def test_fortinet_subject_six_digits(self):
        self.assertEqual(code_of(build("AuthCode: 482915", "Your authentication token code is 482915")), "482915")

    def test_four_digit_code_in_body(self):
        raw = build("Giriş doğrulaması", "Merhaba,\n\nDoğrulama kodunuz: 4821\n\nTeşekkürler, © 2026 Örnek A.Ş.")
        self.assertEqual(code_of(raw), "4821")

    def test_turkish_uppercase_keyword(self):
        self.assertEqual(code_of(build("Bildirim", "TEK KULLANIMLIK ŞİFRENİZ 7391 OLARAK BELİRLENMİŞTİR")), "7391")

    def test_html_only_base64(self):
        html = ("<html><head><style>.x{color:#123456}</style></head><body>"
                "<p>Order #998877 &amp; ref 20261006</p><p>Your verification code is <b>305112</b></p>"
                "</body></html>")
        self.assertEqual(code_of(build("Sign-in attempt", html=html, cte="base64")), "305112")

    def test_quoted_printable(self):
        raw = build("Security alert", "Use one-time passcode 6720 to continue. Valid for 5 minutes.",
                    cte="quoted-printable")
        self.assertEqual(code_of(raw), "6720")

    def test_ignores_dates_times_years_and_phones(self):
        body = ("Talep 06.10.2026 saat 14:32 tarihinde oluşturuldu. Destek: +905321234567\n"
                "Onay kodunuz 918273 dir.\n© 2026")
        self.assertEqual(code_of(build("Bilgilendirme", body)), "918273")

    def test_prefers_keyword_over_unrelated_number(self):
        body = "Ticket 55555 updated.\n\nYour code: 1234"
        self.assertEqual(code_of(build("Update", body)), "1234")

    def test_single_number_without_keyword(self):
        self.assertEqual(code_of(build("VPN", "770142")), "770142")

    def test_ambiguous_numbers_without_keyword_give_up(self):
        self.assertIsNone(code_of(build("Newsletter", "Save 1500 TL on 3000 TL orders")))

    def test_length_range(self):
        raw = build("Kod", "Kodunuz: 12345")
        self.assertIsNone(code_of(raw, opts(MAIL_CODE_MIN_LEN="6", MAIL_CODE_MAX_LEN="6")))
        self.assertEqual(code_of(raw, opts(MAIL_CODE_MIN_LEN="4", MAIL_CODE_MAX_LEN="6")), "12345")

    def test_custom_regex_group_and_named_group(self):
        raw = build("Login", "PIN=AB-9921 expires soon")
        self.assertEqual(code_of(raw, opts(MAIL_CODE_REGEX=r"PIN=([A-Z]{2}-\d+)")), "AB-9921")
        self.assertEqual(code_of(raw, opts(MAIL_CODE_REGEX=r"PIN=AB-(?P<code>\d+)")), "9921")
        self.assertIsNone(code_of(raw, opts(MAIL_CODE_REGEX=r"token (\d+)")))

    def test_invalid_options_raise(self):
        with self.assertRaises(ValueError):
            opts(MAIL_CODE_REGEX="(unclosed")
        with self.assertRaises(ValueError):
            opts(MAIL_CODE_MIN_LEN="8", MAIL_CODE_MAX_LEN="4")

    def test_header_filters(self):
        o = opts(MAIL_FROM_CONTAINS="fortinet", MAIL_SUBJECT_CONTAINS="authcode")
        self.assertTrue(o.matches_headers("FortiAuth <no-reply@Fortinet.com>", "AuthCode: 1"))
        self.assertFalse(o.matches_headers("someone@example.com", "AuthCode: 1"))
        self.assertFalse(o.matches_headers("no-reply@fortinet.com", "Weekly digest"))


class FakeImap:
    """imaplib.IMAP4'ün kullandığımız kadarını taklit eder."""

    def __init__(self, messages: dict, arrive_after_noops: dict = None):
        self.messages = dict(messages)          # uid -> raw bytes (şu an kutuda olanlar)
        self.pending = arrive_after_noops or {}  # noop sayısı -> {uid: raw}
        self.noops = 0
        self.seen = set()
        self.body_fetches = 0

    def noop(self):
        self.noops += 1
        self.messages.update(self.pending.pop(self.noops, {}))
        return "OK", [b""]

    def uid(self, command, *args):
        if command == "SEARCH":
            criteria = args[-1]
            uids = sorted(self.messages)
            if criteria == "UID *":
                uids = uids[-1:]
            elif criteria.startswith("UID "):
                lo = int(criteria.split()[1].split(":")[0])
                # Gerçek sunucular gibi: n:* yeni mail yokken de son maili döndürür.
                uids = [u for u in uids if u >= lo] or uids[-1:]
            return "OK", [" ".join(map(str, uids)).encode()]
        if command == "FETCH":
            uid, item = int(args[0]), args[1]
            raw = self.messages[uid]
            if "HEADER.FIELDS" in item:
                raw = raw.split(b"\n\n", 1)[0] + b"\n\n"
            else:
                self.body_fetches += 1
            return "OK", [(f"{uid} (UID {uid})".encode(), raw), b")"]
        if command == "STORE":
            self.seen.add(int(args[0]))
            return "OK", [b""]
        raise AssertionError(command)

    def logout(self):
        return "BYE", [b""]


class FetchLoopTests(unittest.TestCase):
    def setUp(self):
        imap_client.USED_UIDS.clear()
        self._sleep = imap_client.time.sleep
        imap_client.time.sleep = lambda _s: None

    def tearDown(self):
        imap_client.time.sleep = self._sleep

    def fetch(self, mail, after, o=None, timeout=1):
        return imap_client.fetch_token_from_imap(
            "h", 993, "u", "p", after_id=after, timeout_sec=timeout,
            log_callback=lambda _m: None, existing_mail_session=mail, opts=o or opts())

    def test_ignores_old_mail_and_waits_for_new(self):
        old = build("AuthCode: 111111")
        new = build("AuthCode: 222222")
        mail = FakeImap({5: old}, {3: {6: new}})
        self.assertEqual(self.fetch(mail, after=5), "222222")
        self.assertEqual(mail.seen, {6})
        self.assertEqual(mail.body_fetches, 0)  # kod konuda bulundu, gövde indirilmedi

    def test_skips_unrelated_newer_mail(self):
        otp = build("Your sign-in code", "Code: 4821")
        news = build("Weekly digest", "Nothing to see", sender="news@example.com")
        mail = FakeImap({1: build("old")}, {1: {2: otp, 3: news}})
        self.assertEqual(self.fetch(mail, after=1), "4821")

    def test_sender_filter(self):
        spoof = build("Code 9999", "code 9999", sender="attacker@evil.test")
        real = build("Code", "code 1234", sender="vpn@corp.example")
        mail = FakeImap({}, {1: {10: real, 11: spoof}})
        self.assertEqual(self.fetch(mail, after=0, o=opts(MAIL_FROM_CONTAINS="corp.example")), "1234")

    def test_same_code_value_from_new_mail_is_accepted(self):
        mail = FakeImap({}, {1: {1: build("AuthCode: 1234")}})
        self.assertEqual(self.fetch(mail, after=0), "1234")
        mail2 = FakeImap({1: build("AuthCode: 1234")}, {1: {2: build("AuthCode: 1234")}})
        self.assertEqual(self.fetch(mail2, after=1), "1234")

    def test_times_out_without_new_mail(self):
        mail = FakeImap({7: build("AuthCode: 123456")})
        self.assertIsNone(self.fetch(mail, after=7, timeout=0.05))


if __name__ == "__main__":
    unittest.main()
