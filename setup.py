"""Сборка комплекта файлов для uniapi init."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).parent
FILES = (
    "README.md",
    "LICENSE",
    ".env.example",
    ".gitignore",
    "cli.py",
    "alembic.ini",
    "domain.yaml",
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "MANIFEST.in",
    "data/categories.csv",
    "data/products.csv",
    "examples/library.json",
)
PATTERNS = (
    "app/**/*.py",
    "app/templates/**/*.html",
    "app/static/**/*.css",
    "app/static/**/*.js",
    "generated/**/*.py",
    "generated/**/*.json",
    "generated/**/*.html",
    "generated/**/*.css",
    "tests/**/*.py",
    "codegen_templates/**/*.j2",
    "alembic/**/*.py",
    "alembic/script.py.mako",
    "docs/er_diagram.*",
    "docs/auth_flowchart.mmd",
    "uniapi_toolkit/*.py",
)


class ProjectBuild(build_py):
    """Файлы исходного приложения изолированы от пакетов в site-packages."""

    def run(self) -> None:
        super().run()
        target = Path(self.build_lib) / "uniapi_toolkit" / "project.zip"
        sources = {ROOT / file for file in FILES}
        for pattern in PATTERNS:
            sources.update(ROOT.glob(pattern))
        with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
            for path in sorted(sources):
                if path.is_symlink():
                    raise ValueError(path)
                archive.write(path, path.relative_to(ROOT).as_posix())


setup(cmdclass={"build_py": ProjectBuild})
