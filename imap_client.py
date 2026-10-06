#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
IMAP 2FA E-posta Okuyucu Modülü
Herhangi bir sağlayıcıdan gelen doğrulama (OTP) kodunu anlık olarak çeker.

Hangi mail okunur?
  Oturum açılırken kutudaki en yüksek UID referans alınır; yalnızca ondan sonra
  gelen mailler aday olur. İsteğe bağlı olarak gönderen / konu filtresiyle
  daraltılır (MAIL_FROM_CONTAINS, MAIL_SUBJECT_CONTAINS). Filtreleme istemci
  tarafında yapılır; böylece MIME ile kodlanmış ve Türkçe karakterli başlıklar
  sunucudan bağımsız olarak doğru eşleşir.

Kod nasıl çıkarılır?
  1. MAIL_CODE_REGEX tanımlıysa o kullanılır ((?P<code>...) grubu, yoksa 1. grup,
     o da yoksa eşleşmenin tamamı).
  2. Tanımlı değilse: konu ve gövdedeki MAIL_CODE_MIN_LEN..MAIL_CODE_MAX_LEN haneli
     bağımsız sayılar aday olur; "code / kod / OTP / doğrulama ..." gibi bir
     anahtar kelimeye yakın olan seçilir.

Ağ yavaşlığında gecikme yaşamamak için:
1. Tek bir SSL oturumu açık tutulur (her döngüde yeniden login olunmaz).
2. Önce sadece FROM/SUBJECT başlıkları çekilir; kod konuda yoksa gövde indirilir.
3. 0.4 saniye aralıklarla NOOP ile yeni UID kontrolü yapılır.
"""

import email
import html
import imaplib
import re
import time
from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from typing import Callable, Iterable, List, Optional, Set, Tuple

# Kodun yakınında geçmesi beklenen kelimeler (Türkçe + İngilizce). Orijinal metinde
# IGNORECASE ile aranır; .lower() "İ" gibi harflerde uzunluğu değiştirip indeksleri kaydırır.
_KEYWORD_RE = re.compile(
    r"code|kod|otp|token|passcode|pin\b|verification|verify|doğrulama|dogrulama|"
    r"şifre|sifre|parola|authenticat|one[- ]time|tek kullanımlık|güvenlik|security|onay",
    re.IGNORECASE,
)
_KEYWORD_WINDOW = 60  # karakter; bundan uzaktaki kelime sayılmaz
NEAR_KEYWORD = "anahtar kelimenin yanında"

# Kod tarafından başarıyla kullanılmış maillerin UID'leri. Kod değeri yerine UID
# tutulur: 4 haneli kodlarda aynı değerin tekrar gelmesi olağandır.
USED_UIDS: Set[int] = set()


# ------------------------------------------------------------- ayarlar ------
@dataclass
class MailOptions:
    from_contains: str = ""
    subject_contains: str = ""
    code_regex: Optional["re.Pattern[str]"] = None
    min_len: int = 4
    max_len: int = 8
    mailbox: str = "INBOX"
    use_ssl: bool = True

    @classmethod
    def from_config(cls, cfg: dict) -> "MailOptions":
        """Config dict'inden okur. Geçersiz regex / hane aralığında ValueError atar."""
        raw_regex = (cfg.get("MAIL_CODE_REGEX") or "").strip()
        try:
            pattern = re.compile(raw_regex, re.IGNORECASE) if raw_regex else None
        except re.error as exc:
            raise ValueError(f"Kod regex'i geçersiz: {exc}") from exc

        try:
            min_len = int(cfg.get("MAIL_CODE_MIN_LEN") or 4)
            max_len = int(cfg.get("MAIL_CODE_MAX_LEN") or 8)
        except ValueError as exc:
            raise ValueError("Kod uzunluğu sayı olmalı") from exc
        if not (1 <= min_len <= max_len <= 12):
            raise ValueError("Kod uzunluğu 1-12 arasında ve en az ≤ en çok olmalı")

        use_ssl = str(cfg.get("MAIL_USE_SSL", "true")).strip().lower() not in ("0", "false", "no", "off")
        return cls(
            from_contains=(cfg.get("MAIL_FROM_CONTAINS") or "").strip(),
            subject_contains=(cfg.get("MAIL_SUBJECT_CONTAINS") or "").strip(),
            code_regex=pattern,
            min_len=min_len,
            max_len=max_len,
            mailbox=(cfg.get("MAIL_MAILBOX") or "INBOX").strip() or "INBOX",
            use_ssl=use_ssl,
        )

    def matches_headers(self, sender: str, subject: str) -> bool:
        if self.from_contains and self.from_contains.lower() not in sender.lower():
            return False
        if self.subject_contains and self.subject_contains.lower() not in subject.lower():
            return False
        return True


# ------------------------------------------------------- kod çıkarma --------
@dataclass
class CodeMatch:
    code: str
    where: str   # "konu" | "gövde"
    reason: str  # kullanıcıya gösterilecek kısa açıklama


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return html.unescape(raw)


def message_text(msg: EmailMessage) -> str:
    """Gövdenin okunabilir metni: text/plain varsa o, yoksa etiketleri silinmiş HTML."""
    plain: List[str] = []
    rich: List[str] = []
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            content = part.get_content()
        except Exception:
            payload = part.get_payload(decode=True) or b""
            content = payload.decode(part.get_content_charset() or "utf-8", errors="ignore")
        (plain if ctype == "text/plain" else rich).append(content)
    if plain:
        return "\n".join(plain)
    return "\n".join(html_to_text(h) for h in rich)


def _regex_code(pattern: "re.Pattern[str]", text: str) -> Optional[str]:
    m = pattern.search(text)
    if not m:
        return None
    if "code" in pattern.groupindex:
        return m.group("code")
    return m.group(1) if pattern.groups else m.group(0)


def _candidates(text: str, min_len: int, max_len: int) -> Iterable[re.Match]:
    # Başka bir sayının/kelimenin parçası olmayan rakam dizileri. Tarih (06.10.2026),
    # saat (14:32), ondalık (1,5) ve sürüm (1.2.3) gibi ayraçla bitişik sayılar dışarıda kalır.
    pattern = re.compile(
        rf"(?<![\w])(?<!\d[.,:/-])(\d{{{min_len},{max_len}}})(?![\w])(?![.,:/-]\d)"
    )
    return pattern.finditer(text)


def _score(text: str, m: re.Match, keyword_spans: List[Tuple[int, int]]) -> float:
    start, end = m.span(1)
    score = 0.0
    for k_start, k_end in keyword_spans:
        if k_end <= start:
            dist = start - k_end
        elif k_start >= end:
            dist = k_start - end
        else:
            continue
        if dist <= _KEYWORD_WINDOW:
            score = max(score, 10.0 - dist / 10.0)
    digits = m.group(1)
    if len(digits) == 4 and re.fullmatch(r"(19|20)\d\d", digits):
        score -= 4  # büyük olasılıkla yıl (© 2026 vb.)
    if start > 0 and text[start - 1] in "+(#":
        score -= 4  # telefon / referans numarası
    return score


def extract_code(subject: str, body: str, opts: MailOptions) -> Optional[CodeMatch]:
    """Konu ve gövdeden OTP kodunu çıkarır; bulamazsa None."""
    if opts.code_regex is not None:
        for where, text in (("konu", subject), ("gövde", body)):
            code = _regex_code(opts.code_regex, text)
            if code:
                return CodeMatch(code, where, "özel regex ile eşleşti")
        return None

    scored: List[Tuple[float, int, CodeMatch]] = []
    for order, (where, text) in enumerate((("konu", subject), ("gövde", body))):
        spans = [k.span() for k in _KEYWORD_RE.finditer(text)]
        for m in _candidates(text, opts.min_len, opts.max_len):
            score = _score(text, m, spans)
            if where == "konu":
                score += 2
            scored.append((score, -order, CodeMatch(m.group(1), where, NEAR_KEYWORD)))

    if not scored:
        return None
    best = max(scored, key=lambda s: (s[0], s[1]))
    if best[0] > 2:  # konu bonusu (+2) tek başına yetmez; anahtar kelime şart
        return best[2]
    # Hiçbir aday bir anahtar kelimeye yakın değil: yalnızca tek ve şüphesiz bir
    # aday varsa onu kabul et, aksi halde yanlış kod göndermektense vazgeç.
    distinct = {s[2].code for s in scored if s[0] >= 0}
    if len(distinct) == 1 and best[0] >= 0:
        return CodeMatch(best[2].code, best[2].where, "mailde tek sayı")
    return None


# ------------------------------------------------------------ IMAP ----------
def _open(imap_server: str, imap_port: int, imap_user: str, imap_pass: str,
          opts: MailOptions, timeout: int) -> imaplib.IMAP4:
    cls = imaplib.IMAP4_SSL if opts.use_ssl else imaplib.IMAP4
    mail = cls(imap_server, imap_port, timeout=timeout)
    mail.login(imap_user, imap_pass)
    status, _ = mail.select(_quote(opts.mailbox))
    if status != "OK":
        raise imaplib.IMAP4.error(f"Posta kutusu seçilemedi: {opts.mailbox}")
    return mail


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _uids(mail: imaplib.IMAP4, criteria: str) -> List[int]:
    status, data = mail.uid("SEARCH", None, criteria)
    if status != "OK" or not data or not data[0]:
        return []
    return sorted(int(x) for x in data[0].split() if x.isdigit())


def _latest_uid(mail: imaplib.IMAP4) -> int:
    uids = _uids(mail, "UID *")
    return uids[-1] if uids else 0


def _fetch_part(mail: imaplib.IMAP4, uid: int, item: str) -> Optional[bytes]:
    status, data = mail.uid("FETCH", str(uid), f"({item})")
    if status != "OK" or not data:
        return None
    for entry in data:
        if isinstance(entry, tuple) and len(entry) >= 2 and isinstance(entry[1], bytes):
            return entry[1]
    return None


def _parse(raw: bytes) -> EmailMessage:
    return email.message_from_bytes(raw, policy=policy.default)


def scan_message(mail: imaplib.IMAP4, uid: int, opts: MailOptions) -> Tuple[Optional[CodeMatch], dict]:
    """Tek bir maili filtreden geçirip kodu çıkarır. (eşleşme, {from, subject, date}) döner;
    filtreye uymayan mailde meta da None döner."""
    raw_hdr = _fetch_part(mail, uid, "BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)]")
    if raw_hdr is None:
        return None, {}
    hdr = _parse(raw_hdr)
    meta = {
        "from": str(hdr.get("From", "") or ""),
        "subject": str(hdr.get("Subject", "") or ""),
        "date": str(hdr.get("Date", "") or ""),
    }
    if not opts.matches_headers(meta["from"], meta["subject"]):
        return None, {}

    # Önce yalnızca konuya bak; çoğu sağlayıcıda gövdeyi indirmeye gerek kalmaz.
    found = extract_code(meta["subject"], "", opts)
    if found and (opts.code_regex is not None or found.reason == NEAR_KEYWORD):
        return found, meta

    raw_full = _fetch_part(mail, uid, "BODY.PEEK[]")
    if raw_full is None:
        return found, meta
    return extract_code(meta["subject"], message_text(_parse(raw_full)), opts), meta


def create_imap_session(
    imap_server: str,
    imap_port: int,
    imap_user: str,
    imap_pass: str,
    opts: Optional[MailOptions] = None,
) -> Tuple[Optional[imaplib.IMAP4], Optional[int]]:
    """
    IMAP bağlantısını kurar, posta kutusunu seçer ve kutudaki en yüksek UID'yi döner.
    Bu oturum açık tutularak 2FA sorgusunda doğrudan kullanılır, böylece sıfırdan
    bağlanma ve login süreleri tamamen bertaraf edilir.
    """
    opts = opts or MailOptions()
    try:
        mail = _open(imap_server, imap_port, imap_user, imap_pass, opts, timeout=10)
        return mail, _latest_uid(mail)
    except Exception:
        return None, None


def get_latest_email_id(imap_server: str, imap_port: int, imap_user: str, imap_pass: str,
                        opts: Optional[MailOptions] = None) -> Optional[int]:
    """Oturum başlamadan önceki en yüksek UID'yi döner."""
    mail, latest = create_imap_session(imap_server, imap_port, imap_user, imap_pass, opts)
    if mail:
        try:
            mail.logout()
        except Exception:
            pass
    return latest


def fetch_token_from_imap(
    imap_server: str,
    imap_port: int,
    imap_user: str,
    imap_pass: str,
    after_id: Optional[int] = None,
    timeout_sec: int = 25,
    log_callback: Optional[Callable[[str], None]] = None,
    stop_check: Optional[Callable[[], bool]] = None,
    existing_mail_session: Optional[imaplib.IMAP4] = None,
    opts: Optional[MailOptions] = None,
) -> Optional[str]:
    """
    after_id (UID) sonrasında gelen maillerden 2FA kodunu yakalar.
    Eğer mevcut bir IMAP oturumu (existing_mail_session) verilmişse onu kullanır,
    böylece yavaş ağlarda SSL el sıkışması ve login beklemesi 0 saniyeye iner.
    """
    opts = opts or MailOptions()

    def _log(msg: str):
        if log_callback:
            log_callback(msg)
        else:
            print(msg)

    _log(f"IMAP: Yeni e-posta bekleniyor (Referans UID > {after_id})...")
    start_time = time.time()

    mail = existing_mail_session
    checked: Set[int] = set()  # bu çağrıda incelenmiş (kod çıkmamış) UID'ler

    def _close():
        if mail:
            try:
                mail.logout()
            except Exception:
                pass

    while time.time() - start_time < timeout_sec:
        if stop_check and stop_check():
            _log("IMAP: İşlem durduruldu.")
            _close()
            return None

        # Eğer oturum yoksa veya koptuysa yeniden bağlan
        if mail is None:
            try:
                mail = _open(imap_server, imap_port, imap_user, imap_pass, opts, timeout=8)
                if after_id is None:
                    after_id = _latest_uid(mail)
            except Exception as e:
                _log(f"IMAP bağlantı denemesi: {e}")
                mail = None
                time.sleep(0.5)
                continue

        try:
            # Gelen kutusunu sunucuyla senkronize et (NOOP)
            mail.noop()

            # "n:*" aralığı, yeni mail yokken de son maili döndürür; istemcide ele.
            floor = after_id or 0
            new_uids = [u for u in _uids(mail, f"UID {floor + 1}:*")
                        if u > floor and u not in checked and u not in USED_UIDS]

            # En yeniden eskiye: birden çok kod geldiyse geçerli olan sonuncusudur.
            for uid in reversed(new_uids):
                found, meta = scan_message(mail, uid, opts)
                checked.add(uid)
                if not found:
                    if meta:
                        _log(f"IMAP: '{meta['subject'][:60]}' mailinde kod bulunamadı (UID {uid}).")
                    continue
                _log(f"IMAP: Yeni 2FA kodu yakalandı: {found.code} "
                     f"({found.where}, {found.reason}; UID {uid})")
                USED_UIDS.add(uid)
                try:
                    mail.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")
                except Exception:
                    pass
                _close()
                return found.code

        except Exception:
            # Oturum koptuysa sıfırla, döngüde yeniden açılacak
            try:
                mail.logout()
            except Exception:
                pass
            mail = None

        time.sleep(0.4)

    _log(f"IMAP: {timeout_sec} saniye içinde yeni 2FA kodu gelmedi.")
    _close()
    return None


def probe_latest_code(
    imap_server: str,
    imap_port: int,
    imap_user: str,
    imap_pass: str,
    opts: MailOptions,
    scan_limit: int = 20,
) -> dict:
    """Ayarlar ekranındaki "Son maili test et" için: filtreye uyan en yeni maillerden
    kod çıkarılabilen ilkini bulur. Hiçbir maili okundu olarak işaretlemez."""
    try:
        mail = _open(imap_server, imap_port, imap_user, imap_pass, opts, timeout=10)
    except Exception as exc:
        return {"ok": False, "error": f"IMAP bağlantısı kurulamadı: {exc}"}
    try:
        uids = _uids(mail, "ALL")[-scan_limit:]
        first_meta = None
        for uid in reversed(uids):
            found, meta = scan_message(mail, uid, opts)
            if meta and first_meta is None:
                first_meta = meta
            if found:
                return {"ok": True, "code": found.code, "where": found.where,
                        "reason": found.reason, **meta}
        if first_meta:
            return {"ok": False, "error": "Filtreye uyan mail var ama kod bulunamadı", **first_meta}
        return {"ok": False, "error": f"Son {len(uids)} mailde filtreye uyan yok"}
    except Exception as exc:
        return {"ok": False, "error": f"Mail okunamadı: {exc}"}
    finally:
        try:
            mail.logout()
        except Exception:
            pass
