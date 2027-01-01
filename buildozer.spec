[app]
title = بانک جامع ضوابط سازه ایران
package.name = smartstructuralreport
package.domain = ir.structuralcode
version = 0.8.1
source.dir = .
source.include_exts = py,kv,json,db,ttf,otf,png,jpg,jpeg,webp,pdf,txt,sh
source.exclude_dirs = .git,.github,bin,.buildozer,tests
requirements = python3,kivy==2.3.1,pillow==10.4.0,arabic-reshaper,python-bidi
orientation = all
fullscreen = 0
android.api = 35
android.minapi = 23
android.ndk = 28c
android.archs = arm64-v8a
android.accept_sdk_license = True
android.enable_androidx = True
p4a.branch = master

[buildozer]
log_level = 2
warn_on_root = 1
