#!/usr/bin/env python3
"""Package vscode-extension/icpc-keyboard into icpc-keyboard.vsix without
any external tool (a .vsix is a zip with a manifest).

    python3 vscode-extension/build_vsix.py [OUTPUT]

The Docker build runs it (the judge serves the result at
/downloads/icpc-keyboard.vsix, and the team PC has it in /opt/icpc/).
"""
import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape, quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'icpc-keyboard')
OUT = os.path.join(HERE, 'icpc-keyboard.vsix')
FILES = {                      # source file -> path inside extension/
    'package.json': 'package.json',
    'extension.js': 'extension.js',
    'README.md': 'README.md',
    'LICENSE': 'LICENSE.txt',
}

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension=".json" ContentType="application/json"/>
  <Default Extension=".js" ContentType="application/javascript"/>
  <Default Extension=".md" ContentType="text/markdown"/>
  <Default Extension=".txt" ContentType="text/plain"/>
  <Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""


def manifest(pkg: dict) -> str:
    kind = pkg.get('extensionKind', [])
    props = {
        'Microsoft.VisualStudio.Code.Engine': pkg['engines']['vscode'],
        'Microsoft.VisualStudio.Code.ExtensionDependencies': ','.join(pkg.get('extensionDependencies', [])),
        'Microsoft.VisualStudio.Code.ExtensionPack': ','.join(pkg.get('extensionPack', [])),
        'Microsoft.VisualStudio.Code.ExtensionKind': ','.join(kind if isinstance(kind, list) else [kind]),
        'Microsoft.VisualStudio.Code.LocalizedLanguages': '',
        'Microsoft.VisualStudio.Services.GitHubFlavoredMarkdown': 'true',
        'Microsoft.VisualStudio.Services.Content.Pricing': 'Free',
    }
    prop_xml = '\n'.join(f'      <Property Id={quoteattr(k)} Value={quoteattr(v)} />' for k, v in props.items())
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011" xmlns:d="http://schemas.microsoft.com/developer/vsx-schema-design/2011">
  <Metadata>
    <Identity Language="en-US" Id={quoteattr(pkg['name'])} Version={quoteattr(pkg['version'])} Publisher={quoteattr(pkg['publisher'])} />
    <DisplayName>{escape(pkg.get('displayName', pkg['name']))}</DisplayName>
    <Description xml:space="preserve">{escape(pkg.get('description', ''))}</Description>
    <Tags></Tags>
    <Categories>{escape(','.join(pkg.get('categories', [])))}</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
{prop_xml}
    </Properties>
    <License>extension/LICENSE.txt</License>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true" />
    <Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true" />
  </Assets>
</PackageManifest>
"""


def main() -> int:
    with open(os.path.join(SRC, 'package.json'), encoding='utf-8') as f:
        pkg = json.load(f)
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', CONTENT_TYPES)
        zf.writestr('extension.vsixmanifest', manifest(pkg))
        for src, dst in FILES.items():
            zf.write(os.path.join(SRC, src), 'extension/' + dst)
    print(f'wrote {out} ({pkg["publisher"]}.{pkg["name"]} {pkg["version"]})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
