import sys
from pathlib import Path

# 将 scripts 目录添加到 sys.path，确保可以被导入
scripts_path = Path(__file__).parent / "scripts"
if scripts_path.exists() and str(scripts_path) not in sys.path:
    sys.path.insert(0, str(scripts_path))