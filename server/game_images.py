"""The game's images kept by the server itself (fork, user request 2026-12-20): a dedicated server has no game client, so it cannot dump the
images (the BepInEx plugin's dump, plugin/Images.cs: atlas pages *.png, their index dizin.json, names and texts *.json) that the character
editor, the World Editor and the in-game pages show. They come from a player's client instead: the OpenOrbit client sends its dump as a zip
when the server has none (remote_gateway.py POST /api/images), or the admin imports the zip on the panel (panel.py /api/images/import).
They are kept in <save folder>/game_images; panel.game_image serves them when there is no client folder.
Standard library only."""
import json, os, re, shutil, tempfile, zipfile

import paths as PTH

NAME = re.compile(r'[\w.-]{1,120}\.(png|json)')
MAX_FILES = 400
MAX_TOTAL = 600 * 1024 * 1024           # unpacked: a dump is about 110 MB
MAX_UPLOAD = 400 * 1024 * 1024


def folder():
    return os.path.join(PTH.SAVE, 'game_images')


def ready(path=None):
    """Are the images there (the index is written last)?"""
    return os.path.isfile(os.path.join(path or folder(), 'dizin.json'))


class ImageError(ValueError):
    pass


def install(zip_path, dest=None):
    """A zip of the plugin's image folder -> installed into dest (replacing what was there), or ImageError. Only flat *.png and *.json
    files (in the zip's root or one folder), a valid dizin.json, sizes within limits."""
    dest = dest or folder()
    try:
        z = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError):
        raise ImageError('Not a zip file.')
    with z:
        files = [i for i in z.infolist() if not i.is_dir()]
        if not files or len(files) > MAX_FILES or sum(i.file_size for i in files) > MAX_TOTAL:
            raise ImageError('The zip does not look like the game images.')
        names = {}
        for i in files:
            parts = i.filename.replace('\\', '/').split('/')
            base = parts[-1]
            if len(parts) > 2 or '..' in parts or i.filename.startswith(('/', '\\')) or not NAME.fullmatch(base):
                raise ImageError('The zip does not look like the game images.')
            names[base] = i
        if 'dizin.json' not in names:
            raise ImageError('The zip has no dizin.json: zip the BepInEx/openorbit/images folder of a game client.')
        try:
            index = json.loads(z.read(names['dizin.json']).decode('utf8'))
        except (ValueError, UnicodeDecodeError):
            raise ImageError('The zip does not look like the game images.')
        if not isinstance(index, dict) or 'pages' not in index:
            raise ImageError('The zip does not look like the game images.')
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = tempfile.mkdtemp(prefix='.game_images_', dir=os.path.dirname(dest))
        try:
            for base, i in names.items():
                if base == 'dizin.json':
                    continue
                with z.open(i) as src, open(os.path.join(tmp, base), 'wb') as out:
                    shutil.copyfileobj(src, out)
            with open(os.path.join(tmp, 'dizin.json'), 'wb') as out:          # last, like the plugin: a half copy never counts
                out.write(z.read(names['dizin.json']))
            old = dest + '.old'
            shutil.rmtree(old, ignore_errors=True)
            if os.path.isdir(dest):
                os.replace(dest, old)
            os.replace(tmp, dest)
            shutil.rmtree(old, ignore_errors=True)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    return len(names)


def install_stream(stream, length, dest=None):
    """An uploaded zip (a request body of length bytes) -> install()."""
    if not 0 < length <= MAX_UPLOAD:
        raise ImageError('The zip is too large.' if length > 0 else 'Not a zip file.')
    fd, path = tempfile.mkstemp(suffix='.zip')
    try:
        with os.fdopen(fd, 'wb') as out:
            left = length
            while left:
                b = stream.read(min(1 << 20, left))
                if not b:
                    raise ImageError('The upload stopped.')
                out.write(b)
                left -= len(b)
        return install(path, dest)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
