"""兼容垫片：项目元数据统一声明在 pyproject.toml。

现代 pip（>=21.3）直接读 pyproject.toml 完成可编辑安装；
此文件让稍旧的 pip 也能找到 setuptools 构建入口。
要求 Python >= 3.10。
"""
from setuptools import setup

if __name__ == "__main__":
    setup()
