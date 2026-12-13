"""Generate a scoped local CA and one 180-day server certificate with OpenSSL."""
import hashlib
import ipaddress
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import tempfile

def hosts_from(raw):
    result = []
    for value in raw.split(","):
        h = value.strip().lower()
        if not h:
            raise ValueError("empty hostname")
        try:
            h = str(ipaddress.ip_address(h))
            if "%" in h:
                raise ValueError
        except ValueError:
            if len(h) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in h.split(".")):
                raise ValueError(f"invalid hostname: {h}") from None
        if h not in result:
            result.append(h)
    return result

def authority(host, port):
    bracketed = f"[{host}]" if ":" in host else host
    return bracketed if port == 443 else f"{bracketed}:{port}"

def generate(out, hosts):
    out = Path(out).resolve()
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    def run(*args):
        subprocess.run(["openssl", *map(str, args)], check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, text=True, umask=0o077)
    with tempfile.TemporaryDirectory(prefix="macremote-ca-") as directory:
        tmp = Path(directory)
        rootkey = tmp / "ca.key"
        config = tmp / "extensions.cnf"
        entries = []
        for i, host in enumerate(hosts, 1):
            try:
                ipaddress.ip_address(host)
                kind = "IP"
            except ValueError:
                kind = "DNS"
            entries.append(f"{kind}.{i} = {host}")
        config.write_text(
            "[req]\ndistinguished_name = dn\nprompt = no\n[dn]\nCN = MacRemote Dedicated Local CA\n"
            "[root]\nbasicConstraints = critical,CA:TRUE,pathlen:0\nkeyUsage = critical,keyCertSign,cRLSign\n"
            "subjectKeyIdentifier = hash\n"
            "[leaf]\nbasicConstraints = critical,CA:FALSE\nkeyUsage = critical,digitalSignature\n"
            "extendedKeyUsage = serverAuth\nsubjectAltName = @alt\nsubjectKeyIdentifier = hash\n"
            "authorityKeyIdentifier = keyid,issuer\n[alt]\n" + "\n".join(entries) + "\n",
            encoding="utf-8",
        )
        leafkey = out / "server.key"
        csr = tmp / "server.csr"
        run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", rootkey)
        run("req", "-new", "-x509", "-key", rootkey, "-out", out/"ca.crt", "-days", "365", "-sha256",
            "-set_serial", "0x"+secrets.token_hex(16), "-config", config, "-extensions", "root")
        run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", leafkey)
        run("req", "-new", "-key", leafkey, "-out", csr, "-config", config, "-subj", "/CN=MacRemote Host")
        run("x509", "-req", "-in", csr, "-CA", out/"ca.crt", "-CAkey", rootkey, "-out", out/"server.crt",
            "-set_serial", "0x"+secrets.token_hex(16), "-days", "180", "-sha256", "-extfile", config, "-extensions", "leaf")
        # Root key and CSR are deleted with the private temporary directory.
        os.chmod(leafkey, 0o600)
        os.chmod(out/"ca.crt", 0o644)
        os.chmod(out/"server.crt", 0o644)
        # DER version for mobile certificate installation, no private keys.
        der = ssl.PEM_cert_to_DER_cert((out/"ca.crt").read_text())
        (out/"ca.cer").write_bytes(der)
    return hashlib.sha256(der).hexdigest().upper()

def context(cert, key):
    if Path(key).stat().st_mode & 0o077:
        raise ValueError("TLS private key permissions must be 600 (chmod 600 server.key)")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(cert), str(key))
    return ctx
