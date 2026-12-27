"""Small helpers that every other folder may use; they do not walk through folders.

- `inputs`: check what a caller gives: a list of paths, one of several choices
- `paths`: paths with forward slashes on every platform
- `names`: file names that every platform accepts, numbered names, name cases
- `categories`: `images` for `.jpg`, by the extension of a name
- `sizes`: `"1 MB"` as a number, and back
- `changes`: what every change of files has in common: `if_exists`, and its result
- `atomic`: write files that are never left half done
- `defaults`: the folder and file names that are ignored, cleaned or protected
- `progress`: the meter on standard error
"""
