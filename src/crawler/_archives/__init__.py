"""Read the files in zip, tar.gz and gz archives. Start with `reader`.

- `reader`: `iter_archive_members` yields one file after the other, within limits
  that stop zip bombs
- `zip_members`: open a file in a zip archive, or say why it cannot be read
- `deflate64`: a compression method of Windows Explorer that Python does not know
"""
