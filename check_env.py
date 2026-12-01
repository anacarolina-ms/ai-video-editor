"""Validação de ambiente antes de iniciar o bot.

Verifica Python 3.11+, FFmpeg/FFprobe no PATH, GPU/CUDA, `.env` e credenciais do Drive.
Pode ser executado diretamente via `python check_env.py`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from config import BASE_DIR, load_settings

FFMPEG_INSTALL_HELP = """
FFmpeg não encontrado no PATH do sistema!
Para instalar rapidamente no Windows (PowerShell):
  1. Execute: winget install -e --id Gyan.FFmpeg
  2. Feche e abra um novo terminal PowerShell.
  3. Teste com: ffmpeg -version

Alternativa manual:
  Baixe em https://www.gyan.dev/ffmpeg/builds/ (ffmpeg-release-essentials.zip),
  extraia para C:\\ffmpeg e adicione C:\\ffmpeg\\bin às Variáveis de Ambiente (PATH).
""".strip()


def check_python_version() -> tuple[bool, str]:
    version = sys.version_info
    ok = version >= (3, 11)
    msg = f"Python {version.major}.{version.minor}.{version.micro}"
    if not ok:
        msg += " (necessário Python 3.11 ou superior)"
    return ok, msg


def check_binary(name: str) -> tuple[bool, str]:
    binary_path = shutil.which(name)
    if not binary_path:
        return False, f"{name} não encontrado no PATH"
    try:
        result = subprocess.run(
            [binary_path, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        first_line = (result.stdout or result.stderr).splitlines()[0] if (result.stdout or result.stderr) else ""
        return True, f"{binary_path} ({first_line})"
    except Exception as exc:
        return False, f"Erro ao executar {name}: {exc}"


def check_nvidia_gpu() -> tuple[bool, str]:
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return False, "GPU NVIDIA não detectada (Faster-Whisper usará CPU int8)"
    try:
        result = subprocess.run(
            [nvidia_smi, "--query-gpu=name,memory.total", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return True, f"GPU detectada: {result.stdout.strip()}"
        return False, "nvidia-smi não retornou GPU ativa (usará CPU)"
    except Exception:
        return False, "Não foi possível consultar nvidia-smi (usará CPU)"


def check_remotion_setup() -> tuple[bool, str]:
    node_bin = shutil.which("node")
    if not node_bin:
        return False, "Node.js não encontrado no PATH (necessário para Remotion; fallback FFmpeg disponível)"
    remotion_dir = BASE_DIR / "packages" / "remotion"
    node_modules = remotion_dir / "node_modules"
    if not node_modules.is_dir():
        return (
            False,
            "packages/remotion/node_modules ausente — rode: cd packages/remotion && npm install && npx remotion browser ensure",
        )
    return True, f"Node.js ({node_bin}) + packages/remotion/node_modules prontos"


def validate_environment(*, strict_secrets: bool = True) -> bool:
    """Executa todas as verificações e retorna True se os requisitos obrigatórios passarem."""
    all_ok = True

    py_ok, py_msg = check_python_version()
    print(f"[{'OK' if py_ok else 'ERRO'}] {py_msg}")
    all_ok = all_ok and py_ok

    ffmpeg_ok, ffmpeg_msg = check_binary("ffmpeg")
    print(f"[{'OK' if ffmpeg_ok else 'ERRO'}] {ffmpeg_msg}")
    if not ffmpeg_ok:
        print(f"\n{FFMPEG_INSTALL_HELP}\n")
        all_ok = False

    ffprobe_ok, ffprobe_msg = check_binary("ffprobe")
    print(f"[{'OK' if ffprobe_ok else 'ERRO'}] {ffprobe_msg}")
    all_ok = all_ok and ffprobe_ok

    gpu_ok, gpu_msg = check_nvidia_gpu()
    print(f"[{'OK' if gpu_ok else 'INFO'}] {gpu_msg}")

    remotion_ok, remotion_msg = check_remotion_setup()
    print(f"[{'OK' if remotion_ok else 'INFO'}] Remotion: {remotion_msg}")

    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        print(f"[{'ERRO' if strict_secrets else 'AVISO'}] Arquivo .env não encontrado. Copie .env.example para .env.")
        if strict_secrets:
            all_ok = False
    else:
        try:
            settings = load_settings(require_secrets=strict_secrets)
            print("[OK] Variáveis obrigatórias do .env carregadas.")
            if settings.google_drive_credentials_file.exists():
                token_status = (
                    "autenticado (token.json presente)"
                    if settings.google_drive_token_file.exists()
                    else "credentials.json encontrado — rode `python sync_assets.py` para autenticar"
                )
                print(f"[OK] Google Drive OAuth: {token_status}")
            else:
                print(
                    f"[AVISO] Google Drive OAuth: {settings.google_drive_credentials_file.name} não encontrado "
                    "(necessário para sincronizar as 14 pastas compartilhadas e subir o vídeo 4K no Drive)."
                )
        except ValueError as exc:
            print(f"[ERRO] {exc}")
            all_ok = False

    return all_ok


def ensure_ffmpeg_available() -> None:
    """Lança RuntimeError com instruções claras caso ffmpeg/ffprobe não estejam no PATH."""
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError(FFMPEG_INSTALL_HELP)


if __name__ == "__main__":
    success = validate_environment(strict_secrets=True)
    if success:
        print("\nAmbiente pronto para rodar o bot (`python bot.py`).")
        sys.exit(0)
    print("\nCorrija os itens marcados com [ERRO] acima antes de rodar o bot.")
    sys.exit(1)
