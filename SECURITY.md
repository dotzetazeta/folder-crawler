# Security policy

## Supported versions

Only the latest release of `folder-crawler` gets security fixes. Upgrade with
`pip install --upgrade folder-crawler` before you report a problem.

## Reporting a vulnerability

Please do not open a public issue for a security problem.

Report it privately through GitHub instead:

1. Open the [Security tab](https://github.com/dotzetazeta/folder-crawler/security) of the
   repository.
2. Choose **Report a vulnerability**.
3. Describe the problem, the version you use, and the steps or a file that shows it.

You get an answer within 7 days. When the problem is confirmed, a fixed release is
published and the advisory is made public with credit to you, unless you prefer
otherwise.

## Scope

folder-crawler reads the files you point it at and never sends data anywhere on its own.
Problems that matter most are ones where a crafted file or archive makes it write
outside the target directory, use too much memory or disk, or run code.
