"""Read the files in zip, tar.gz, gz and 7z archives. Start with `reader`.

- `reader`: `iter_archive_members` yields one file after the other
- `limits`: how much an archive may produce, which stops zip bombs
- `member`: `ArchiveMember`, what is known of a file before it is read
- `zip_members`: open a file in a zip archive, or say why it cannot be read
- `deflate64`: a compression method of Windows Explorer that Python does not know
- `seven_zip`: `.7z` files, with the optional package py7zr
"""
