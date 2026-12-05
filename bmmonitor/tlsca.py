"""Lähiverkon HTTPS: ohjelman oma paikallinen varmentaja (CA) ja palvelinvarmenne koneen osoitteille.

Varmentaja luodaan kerran config-kansioon (voimassa 10 vuotta) ja asennetaan käyttäjän laitteisiin luotetuksi
(iPad/iPhone, Android, Windows, macOS). Palvelinvarmenne myönnetään koneen nykyisille osoitteille ja nimille
(SAN: IP-osoitteet, localhost, koneen nimi ja nimi.local) 397 päiväksi – Applen raja käyttäjän asentamien
varmentajien palvelinvarmenteille on 825 päivää, julkisille 398. Varmenne uusitaan, kun osoitteet muuttuvat tai
voimassaoloa on alle 30 päivää. Yksityiset avaimet tallennetaan vain tälle koneelle (tiedosto-oikeudet 0600).
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import re
import logging
import os
import ssl
from pathlib import Path

log = logging.getLogger("bmmonitor.tlsca")

CA_DAYS = 3650
CERT_DAYS = 397
RENEW_DAYS = 30
CA_FILE, CA_KEY = "lan-ca.crt", "lan-ca.key"
SRV_FILE, SRV_KEY = "lan-server.crt", "lan-server.key"


def _write_private(path: Path, data: bytes):
    path.write_bytes(data)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _now():
    return dt.datetime.now(dt.timezone.utc)


def ensure_ca(d: Path, hostname: str = ""):
    """Paikallinen varmentaja: luodaan, jos puuttuu. Palauttaa (avain, varmenne)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    kf, cf = d / CA_KEY, d / CA_FILE
    if kf.exists() and cf.exists():
        try:
            key = serialization.load_pem_private_key(kf.read_bytes(), password=None)
            cert = x509.load_pem_x509_certificate(cf.read_bytes())
            if cert.not_valid_after_utc > _now() + dt.timedelta(days=CERT_DAYS):
                return key, cert
        except (ValueError, OSError):
            log.warning("Lähiverkon varmentaja: tiedostot vioittuneet – luodaan uusi")
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"BM Monitor local CA ({hostname or 'this computer'})"[:64]),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Monitor for Amateur Radio")])
    now = _now()
    ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                                         encipher_only=False, decipher_only=False), critical=True)
            .add_extension(ski, critical=False)
            .sign(key, hashes.SHA256()))
    d.mkdir(parents=True, exist_ok=True)
    _write_private(kf, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    cf.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    log.info("Lähiverkon varmentaja luotu (%s)", fingerprint(cert))
    return key, cert


def fingerprint(cert) -> str:
    from cryptography.hazmat.primitives import hashes
    h = cert.fingerprint(hashes.SHA256()).hex().upper()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


def _names(ips: list[str], hostname: str, extra=()) -> tuple[set[str], set[str]]:
    dns = {"localhost"} | {n.lower() for n in extra if n and re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*", n)}
    if hostname:
        short = hostname.split(".")[0].lower()
        dns |= {short, short + ".local", hostname.lower()}
    ipset = {"127.0.0.1"}
    for a in ips:
        try:
            ipset.add(str(ipaddress.ip_address(a)))
        except ValueError:
            pass
    return dns, ipset


def ensure_server_cert(d: Path, ips: list[str], hostname: str, extra_names=()) -> bool:
    """Palvelinvarmenne koneen osoitteille. Palauttaa True, jos varmenne luotiin tai uusittiin."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    ca_key, ca_cert = ensure_ca(d, hostname)
    dns, ipset = _names(ips, hostname, extra_names)
    cf, kf = d / SRV_FILE, d / SRV_KEY
    if cf.exists() and kf.exists():
        try:
            cur = x509.load_pem_x509_certificate(cf.read_bytes())
            san = cur.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have_dns = set(san.get_values_for_type(x509.DNSName))
            have_ip = {str(i) for i in san.get_values_for_type(x509.IPAddress)}
            fresh = cur.not_valid_after_utc - _now() > dt.timedelta(days=RENEW_DAYS)
            same_ca = cur.issuer == ca_cert.subject
            if fresh and same_ca and have_dns == dns and have_ip == ipset:
                return False
        except (ValueError, OSError, x509.ExtensionNotFound):
            pass
    key = ec.generate_private_key(ec.SECP256R1())
    now = _now()
    cn = (hostname.split(".")[0] if hostname else "bmmonitor")[:64] or "bmmonitor"
    alt = [x509.DNSName(n) for n in sorted(dns)] + [x509.IPAddress(ipaddress.ip_address(i)) for i in sorted(ipset)]
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
            .issuer_name(ca_cert.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=CERT_DAYS))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    _write_private(kf, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    cf.write_bytes(cert.public_bytes(serialization.Encoding.PEM) + ca_cert.public_bytes(serialization.Encoding.PEM))
    log.info("Lähiverkon palvelinvarmenne: %s", ", ".join(sorted(dns) + sorted(ipset)))
    return True


def ssl_context(d: Path) -> ssl.SSLContext:
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(d / SRV_FILE), str(d / SRV_KEY))
    return ctx


def ca_info(d: Path) -> dict:
    """Varmentajan julkiset tiedot sivulle: nimi, sormenjälki, voimassaolo."""
    from cryptography import x509
    try:
        cert = x509.load_pem_x509_certificate((d / CA_FILE).read_bytes())
    except (OSError, ValueError):
        return {}
    out = {"name": cert.subject.rfc4514_string(), "fingerprint": fingerprint(cert),
           "until": cert.not_valid_after_utc.date().isoformat()}
    try:                                            # palvelinvarmenteen osoitteet: iPadin osoitteen pitää olla listalla
        srv = x509.load_pem_x509_certificate((d / SRV_FILE).read_bytes())
        san = srv.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        out["names"] = sorted(san.get_values_for_type(x509.DNSName)) + sorted(str(i) for i in san.get_values_for_type(x509.IPAddress))
        out["server_until"] = srv.not_valid_after_utc.date().isoformat()
    except (OSError, ValueError, x509.ExtensionNotFound):
        pass
    return out


def ca_pem(d: Path) -> bytes:
    return (d / CA_FILE).read_bytes()
