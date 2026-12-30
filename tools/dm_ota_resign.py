#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把自签证书"抄"成原厂那张：主体/序列号/有效期/无扩展全部照抄，只换公私钥；
然后重签 OTA 包，产出 *_k2.suf + 新的 cert_custom.rsa / p7_custom.der"""
import os, io, zipfile, hashlib, base64, datetime

from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7

W = r"D:\study\2026-12-25-14-53-34\qemu_work"
SRC_SUF = os.path.join(W, "newpkg", "ota_self", "bhcn-t3103c_update_custom.suf")
ORIG_RSA = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE\cert_custom.rsa"
OUT = os.path.join(W, "newpkg", "ota_self_k2")


def b64(b):
    return base64.b64encode(b).decode()


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 22), b""):
            h.update(c)
    return h.digest()


def main():
    os.makedirs(OUT, exist_ok=True)
    orig = pkcs7.load_der_pkcs7_certificates(open(ORIG_RSA, "rb").read())[0]
    print("原证书:", orig.subject.rfc4514_string())
    print("  序列号 %s  有效期 %s -> %s" % (hex(orig.serial_number),
                                            orig.not_valid_before_utc, orig.not_valid_after_utc))

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cert = (x509.CertificateBuilder()
            .subject_name(orig.subject)          # 原样照抄
            .issuer_name(orig.issuer)
            .public_key(key.public_key())
            .serial_number(orig.serial_number)   # 照抄
            .not_valid_before(orig.not_valid_before_utc)
            .not_valid_after(orig.not_valid_after_utc)
            .sign(key, hashes.SHA256()))         # 无扩展，与原证书一致
    open(os.path.join(OUT, "key_k2.pem"), "wb").write(
        key.private_bytes(serialization.Encoding.PEM,
                          serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()))
    open(os.path.join(OUT, "cert_k2.pem"), "wb").write(
        cert.public_bytes(serialization.Encoding.PEM))
    print("新证书:", cert.subject.rfc4514_string(),
          "  序列号 %s" % hex(cert.serial_number),
          "  有效期 %s -> %s" % (cert.not_valid_before_utc, cert.not_valid_after_utc))

    z = zipfile.ZipFile(SRC_SUF)
    names = [i.filename for i in z.infolist()]
    data_names = [n for n in names if not n.startswith("META-INF/CERT")
                  and n != "META-INF/MANIFEST.MF"]
    print("数据条目 %d 个" % len(data_names))

    # 先落盘各条目（解压后），再算摘要 → 与新包解压后内容必然一致
    tmp = os.path.join(OUT, "parts")
    os.makedirs(tmp, exist_ok=True)
    digests = []
    for n in data_names:
        p = os.path.join(tmp, n.replace("/", "_"))
        with z.open(n) as r, open(p, "wb") as w:
            for c in iter(lambda: r.read(1 << 22), b""):
                w.write(c)
        digests.append((n, sha_file(p)))
        print("   %-42s %.1f MB" % (n, os.path.getsize(p) / 1048576))

    man = b"Manifest-Version: 1.0\n\n"
    secs = []
    for n, d in digests:
        sec = ("Name: %s\nSHA-256-Digest: %s\n\n" % (n, b64(d))).encode()
        secs.append(sec)
        man += sec
    sf = ("Signature-Version: 1.0\nCreated-By: 1.0 (Android SignApk)\n"
          "SHA-256-Digest-Manifest: %s\n\n" % b64(hashlib.sha256(man).digest())).encode()
    for sec in secs:
        nm = sec.split(b"\n")[0][6:].decode()
        sf += ("Name: %s\nSHA-256-Digest: %s\n\n" % (nm, b64(hashlib.sha256(sec).digest()))).encode()
    rsa_der = (pkcs7.PKCS7SignatureBuilder().set_data(sf)
               .add_signer(cert, key, hashes.SHA256())
               .sign(serialization.Encoding.DER,
                     [pkcs7.PKCS7Options.DetachedSignature,
                      pkcs7.PKCS7Options.Binary,
                      pkcs7.PKCS7Options.NoAttributes]))

    suf = os.path.join(OUT, "bhcn-t3103c_update_custom_k2.suf")
    with zipfile.ZipFile(suf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as o:
        for n in data_names:
            p = os.path.join(tmp, n.replace("/", "_"))
            with o.open(n, "w") as w, open(p, "rb") as r:
                for c in iter(lambda: r.read(1 << 22), b""):
                    w.write(c)
        o.writestr("META-INF/MANIFEST.MF", man)
        o.writestr("META-INF/CERT.SF", sf)
        o.writestr("META-INF/CERT.RSA", rsa_der)
    print("包 %.1f MB -> %s" % (os.path.getsize(suf) / 1048576, suf))

    open(os.path.join(OUT, "cert_custom.rsa"), "wb").write(rsa_der)
    dg = b64(sha_file(suf))
    p7 = (pkcs7.PKCS7SignatureBuilder().set_data(dg.encode())
          .add_signer(cert, key, hashes.SHA256())
          .sign(serialization.Encoding.DER,
                [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary,
                 pkcs7.PKCS7Options.NoAttributes]))
    open(os.path.join(OUT, "p7_custom.der"), "wb").write(p7)
    open(os.path.join(OUT, "suf.sha256"), "w").write(dg)
    print("cert_custom.rsa %d B  p7_custom.der %d B" % (len(rsa_der), len(p7)))

    # 校验：两证书字段一致性
    n2 = pkcs7.load_der_pkcs7_certificates(rsa_der)[0]
    same = (n2.subject == orig.subject and n2.issuer == orig.issuer
            and n2.serial_number == orig.serial_number
            and n2.not_valid_before_utc == orig.not_valid_before_utc
            and n2.not_valid_after_utc == orig.not_valid_after_utc
            and len(list(n2.extensions)) == len(list(orig.extensions)))
    print("字段与原证书一致:", same)
    print("模数是否不同:", n2.public_key().public_numbers().n != orig.public_key().public_numbers().n)


if __name__ == "__main__":
    main()
