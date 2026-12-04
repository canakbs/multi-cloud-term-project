"""Cross-platform packaging script for the AWS Lambda PDF processor."""

from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


def main() -> None:
    lambda_dir = Path(__file__).resolve().parent
    build_dir = lambda_dir / ".build"
    dist_dir = lambda_dir / "dist"
    zip_path = dist_dir / "lambda.zip"

    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True)
    dist_dir.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "-r",
            str(lambda_dir / "requirements.txt"),
            "-t",
            str(build_dir),
        ],
        check=True,
    )

    shutil.copy2(lambda_dir / "handler.py", build_dir / "handler.py")

    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(build_dir.rglob("*")):
            if file_path.is_file() and "__pycache__" not in file_path.parts:
                arcname = file_path.relative_to(build_dir).as_posix()
                zf.write(file_path, arcname)

    shutil.rmtree(build_dir)
    print(f"Built Lambda package: {zip_path} ({zip_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
