# Third-party notices

The [Apache License](LICENSE) covers the original JobHunter AI code. It does not relicense other projects, fonts, job listings, candidate documents, training data, model weights or provider services.

## Browser application

The [frontend license collection](frontend/public/third-party-licenses.txt) contains the license files installed for all twelve runtime entries in the reviewed npm lockfile, including the ISC and MIT notices for Lucide and Feather. Keep these notices with distributed frontend builds. The release includes a project-specific briefcase favicon. The former starter logos and social icon sheet have been removed.

The HTML requests DM Sans and DM Mono from Google Fonts. No font files are included. Loading the browser app can contact Google's font servers. If fonts are later bundled, preserve the corresponding font licenses. The CLI demo does not load them.

## Python application

The [dependency inventory](docs/dependencies.csv) records Python and npm package metadata for the reviewed environments. License expressions are for orientation. Keep upstream notices with any binaries you distribute, including bundled components in native wheels and container layers.

| Component | Role and terms |
| --- | --- |
| [pypdf](https://github.com/py-pdf/pypdf) | Text extraction. [BSD-3-Clause notice](licenses/pypdf.txt). Scanned documents need separate OCR. |
| [Typst Python bindings](https://github.com/messense/typst-py) | PDF rendering with an application-owned template. [Apache-2.0](licenses/typst.txt). |
| [PyJWT](https://github.com/jpadilla/pyjwt) | OIDC signature and claim validation. [MIT notice](licenses/pyjwt.txt). |
| [JobSpy](https://github.com/speedyapply/JobSpy) | Job-source adapter. [MIT notice](licenses/python-jobspy.txt). Service permissions are separate. |
| [certifi](https://github.com/certifi/python-certifi) and [tqdm](https://github.com/tqdm/tqdm) | Preserve applicable MPL-2.0 and MIT notices and corresponding source obligations if redistributing covered files. |

## Optional services and training

The [MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) declares Apache-2.0. No trained weights, external datasets or actual candidate records are distributed here. Review the exact model revision, data provenance, privacy permissions and redistribution terms before sharing derived artifacts. The optional training scripts have a separate environment.

Job-source services, Google Fonts, external AI providers, authentication providers and optional container images have separate terms. Use only authorized sources. Verify the licenses and notices of each resolved image before redistributing a container. This review covers the source release.
