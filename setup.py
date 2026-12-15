from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import setup

setup(
    ext_modules=[Pybind11Extension("quant_ledger._native", ["cpp/risk.cpp"], cxx_std=20)],
    cmdclass={"build_ext": build_ext},
)
