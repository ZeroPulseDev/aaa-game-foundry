"""Bounded semantic comparison for independently encoded PNG fixture images."""
import base64
import binascii
import hashlib
import io
import struct
import zlib

from PIL import Image

PNG_URI = 'data:image/png;base64,'
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def png_content(data):
    """Return exact decoded samples plus ordered metadata, validating every chunk."""
    if not data.startswith(PNG_SIGNATURE) or len(data) > 16*1024**2:
        raise ValueError('invalid PNG signature or size')
    cursor, metadata, compressed = 8, [], bytearray()
    repeat_data = False
    while cursor+12 <= len(data):
        size, kind = struct.unpack_from('>I4s', data, cursor)
        end = cursor+12+size
        if end > len(data):
            raise ValueError('truncated PNG chunk')
        body = data[cursor+8:end-4]
        if zlib.crc32(kind+body) != struct.unpack_from('>I', data, end-4)[0]:
            raise ValueError('PNG chunk CRC mismatch')
        if cursor == 8:
            if kind != b'IHDR' or size != 13:
                raise ValueError('invalid PNG header')
            w, h, depth, color = struct.unpack_from('>IIBB', body)
            if not (0 < w*h <= 1024**2 and depth == 8 and color in (0, 2, 3, 4, 6)):
                raise ValueError('fixture PNG requires bounded 8-bit images')
        elif kind == b'IHDR':
            raise ValueError('duplicate PNG header')
        if kind in (b'acTL',b'fcTL',b'fdAT') or (kind[:1].isupper() and kind not in (b'IHDR',b'PLTE',b'IDAT',b'IEND')):
            raise ValueError('unexpected PNG critical or animation chunk')
        if kind == b'IDAT':
            if repeat_data:
                raise ValueError('PNG IDAT chunks must be contiguous')
            compressed.extend(body)
        else:
            repeat_data |= bool(compressed)
            metadata.append((kind, body))
        cursor = end
        if kind == b'IEND':
            if size != 0 or cursor != len(data):
                raise ValueError('invalid terminal PNG chunk')
            break
    else:
        raise ValueError('missing valid terminal PNG chunk')
    # An integrity check independent of the image reader also rejects trailing deflate data.
    inflater = zlib.decompressobj()
    decoded = inflater.decompress(compressed, w*h*5+1024)
    if not decoded or not inflater.eof or inflater.unused_data or inflater.unconsumed_tail:
        raise ValueError('invalid PNG compressed image data')
    with Image.open(io.BytesIO(data), formats=['PNG']) as im:
        im.verify()
    with Image.open(io.BytesIO(data), formats=['PNG']) as im:
        return tuple(metadata), im.mode, im.tobytes()


def equal_embedded_png(left, right):
    if not all(isinstance(x, str) and len(x)<23*1024**2 and x.startswith(PNG_URI) for x in (left, right)):
        return False
    try:
        return png_content(base64.b64decode(left[len(PNG_URI):], validate=True)) == png_content(
            base64.b64decode(right[len(PNG_URI):], validate=True))
    except (ValueError, OSError, SyntaxError, binascii.Error, zlib.error):
        return False


def same_gltf_fixture(actual, expected):
    # All glTF data, including buffer bytes and external reference URIs, stays exact.
    def separate(doc):
        payloads, images = {}, []
        for i, source in enumerate(doc.get('images', [])):
            image = dict(source)
            uri = image.get('uri')
            if isinstance(uri, str) and uri.startswith(PNG_URI):
                payloads[i] = image.pop('uri')
            images.append(image)
        return {**doc, **({'images': images} if 'images' in doc else {})}, payloads

    a, left = separate(actual)
    b, right = separate(expected)
    return a == b and left.keys() == right.keys() and all(equal_embedded_png(left[i], right[i]) for i in left)


def same_texture_manifest(left, right):
    def separate(manifest):
        header=dict(manifest)
        entries, payloads={},{}
        for key,source in header['textures'].items():
            data=dict(source)
            uri,digest=data.pop('uri'),data.pop('sha256')
            if not uri.startswith(PNG_URI) or hashlib.sha256(base64.b64decode(uri[len(PNG_URI):],validate=True)).hexdigest()!=digest:
                raise ValueError('texture does not match its stored hash')
            payloads[key]=uri
            entries[key]=data
        return {**header,'textures':entries},payloads

    try:
        a, ids_a=separate(left)
        b, ids_b=separate(right)
        return a==b and all(equal_embedded_png(uri,ids_b[k]) for k,uri in ids_a.items())
    except (ValueError,TypeError,AttributeError,KeyError):
        return False
