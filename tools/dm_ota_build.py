#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""照 DRIVEMODS 的格式，用自己的密钥造可刷 OTA 包（.suf）。全程流式，不整包进内存。"""
import os, sys, io, time, zipfile, hashlib, base64, datetime

import brotli
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7

BLK = 4096
SRC_ZIP = r"C:\Users\Aipi\Desktop\new\伊兰特刷机包\HM-GEN5W-5.2.2-CN7C.CHN.SOP.T.V1.0.220924-BHCN-T3103C-RELEASE\stage-3\bhcn-t3103c_update_custom.suf"
OUT = r"D:\study\2026-12-25-14-53-34\qemu_work\newpkg\ota_self"
SYS = r"D:\study\2026-12-25-14-53-34\qemu_work\newpkg\system_dm2.img"
VEN = r"D:\study\2026-12-25-14-53-34\qemu_work\dm\vendor_custom.img"


def log(*a):
    print("[%s]" % time.strftime("%H:%M:%S"), *a, flush=True)


def get_key():
    os.makedirs(OUT, exist_ok=True)
    kp, cp = os.path.join(OUT, "key.pem"), os.path.join(OUT, "cert.pem")
    if os.path.exists(kp) and os.path.exists(cp):
        return (serialization.load_pem_private_key(open(kp, "rb").read(), None),
                x509.load_pem_x509_certificate(open(cp, "rb").read()), False)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sub = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "CN"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "CN7C Custom Build"),
        x509.NameAttribute(NameOID.COMMON_NAME, "CN7C OTA K1")])
    now = datetime.datetime.utcnow()
    cert = (x509.CertificateBuilder().subject_name(sub).issuer_name(sub)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .sign(key, hashes.SHA256()))
    open(kp, "wb").write(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    open(cp, "wb").write(cert.public_bytes(serialization.Encoding.PEM))
    return key, cert, True


def gen_transfer(path):
    nblk = os.path.getsize(path) // BLK
    log("扫零块 %s (%d 块)" % (os.path.basename(path), nblk))
    runs, prev = [], None
    zero = bytes(BLK)
    with open(path, "rb") as f:
        for i in range(nblk):
            k = "zero" if f.read(BLK) == zero else "new"
            if k == prev:
                runs[-1][2] += 1
            else:
                runs.append([k, i, 1])
                prev = k
    nz = sum(r[2] for r in runs if r[0] == "zero")
    lines = ["4", str(nblk), "0", "0"] + ["%s %d,%d,%d" % (k, c, s, s) for k, s, c in runs]
    log("  游程 %d 条，零块 %d，数据块 %d" % (len(runs), nz, nblk - nz))
    return ("\n".join(lines) + "\n"), runs, nblk


def gen_newdat(img, runs, brpath):
    c = brotli.Compressor(quality=6, lgwin=24)
    out = open(brpath, "wb")
    total = done = 0
    with open(img, "rb") as f:
        for k, st, cnt in runs:
            if k != "new":
                continue
            f.seek(st * BLK)
            left = cnt
            while left:
                n = min(left, 2048)
                ob = c.process(f.read(n * BLK))
                if ob:
                    out.write(ob)
                    total += len(ob)
                left -= n
                done += n
                if done % 40000 == 0:
                    log("   压缩 %d/%d 块，输出 %.1f MB" % (done, done + 0, total / 1048576))
    tb = c.finish()
    out.write(tb)
    total += len(tb)
    out.close()
    log("  %s = %.1f MB" % (os.path.basename(brpath), total / 1048576))


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(1 << 22)
            if not b:
                break
            h.update(b)
    return h.digest()


def b64(d):
    return base64.b64encode(d).decode()


def main():
    t0 = time.time()
    key, cert, fresh = get_key()
    log("密钥:", "新建" if fresh else "复用", os.path.join(OUT, "cert.pem"))

    z_src = zipfile.ZipFile(SRC_ZIP)
    parts = []
    for n in ["META-INF/com/google/android/update-binary",
              "META-INF/com/google/android/updater-script",
              "compatibility.zip", "recovery_mcuif_svc_static"]:
        p = os.path.join(OUT, os.path.basename(n))
        open(p, "wb").write(z_src.read(n))
        parts.append((n, p))
    meta = z_src.read("META-INF/com/android/metadata").decode()
    meta = meta.replace("post-timestamp=1664095382", "post-timestamp=%d" % int(t0))
    mp = os.path.join(OUT, "metadata")
    open(mp, "w").write(meta)
    parts.insert(0, ("META-INF/com/android/metadata", mp))

    for tag, img in (("system", SYS), ("vendor", VEN)):
        tl, runs, nblk = gen_transfer(img)
        tlp, brp = os.path.join(OUT, tag + ".transfer.list"), os.path.join(OUT, tag + ".new.dat.br")
        open(tlp, "w").write(tl)
        gen_newdat(img, runs, brp)
        pdp = os.path.join(OUT, tag + ".patch.dat")
        open(pdp, "wb").write(b"")
        parts += [(tag + ".new.dat.br", brp), (tag + ".patch.dat", pdp), (tag + ".transfer.list", tlp)]

    log("算条目摘要")
    digests = [(n, sha_file(p)) for n, p in parts]
    man = b"Manifest-Version: 1.0\n\n"
    secs = []
    for n, d in digests:
        sec = ("Name: %s\nSHA-256-Digest: %s\n\n" % (n, b64(d))).encode()
        secs.append(sec)
        man += sec
    sf = ("Signature-Version: 1.0\nCreated-By: 1.0 (Android SignApk)\nSHA-256-Digest-Manifest: %s\n\n"
          % b64(hashlib.sha256(man).digest())).encode()
    for sec in secs:
        nm = sec.split(b"\n")[0][6:].decode()
        sf += ("Name: %s\nSHA-256-Digest: %s\n\n" % (nm, b64(hashlib.sha256(sec).digest()))).encode()
    rsa_der = (pkcs7.PKCS7SignatureBuilder().set_data(sf)
               .add_signer(cert, key, hashes.SHA256())
               .sign(serialization.Encoding.DER,
                     [pkcs7.PKCS7Options.DetachedSignature,
                      pkcs7.PKCS7Options.Binary,
                      pkcs7.PKCS7Options.NoAttributes]))
    open(os.path.join(OUT, "cert_custom.rsa"), "wb").write(rsa_der)

    suf = os.path.join(OUT, "bhcn-t3103c_update_custom.suf")
    log("组装 %s（%d 个条目）" % (suf, len(parts) + 3))
    with zipfile.ZipFile(suf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for n, p in parts:
            with z.open(n, "w") as w, open(p, "rb") as r:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    w.write(b)
        z.writestr("META-INF/MANIFEST.MF", man)
        z.writestr("META-INF/CERT.SF", sf)
        z.writestr("META-INF/CERT.RSA", rsa_der)
    log("包 %.1f MB" % (os.path.getsize(suf) / 1048576))

    dg = b64(sha_file(suf))
    p7 = (pkcs7.PKCS7SignatureBuilder().set_data(dg.encode())
          .add_signer(cert, key, hashes.SHA256())
          .sign(serialization.Encoding.DER,
                [pkcs7.PKCS7Options.DetachedSignature,
                 pkcs7.PKCS7Options.Binary,
                 pkcs7.PKCS7Options.NoAttributes]))
    open(os.path.join(OUT, "p7_custom.der"), "wb").write(p7)
    open(os.path.join(OUT, "suf.sha256"), "w").write(dg)
    log("p7_custom.der %d B  cert_custom.rsa %d B" % (len(p7), len(rsa_der)))
    log("总耗时 %.1f 分钟" % ((time.time() - t0) / 60))


if __name__ == "__main__":
    main()
