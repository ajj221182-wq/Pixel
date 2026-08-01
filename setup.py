from setuptools import setup, find_packages

setup(
    name="pixel",
    version="0.1.0",
    description="Computer activity monitor and reporter",
    packages=find_packages(),
    package_data={"pixel": ["reports/templates/*.html"]},
    install_requires=[
        "pynput>=1.7.6",
        "mss>=9.0.0",
        "Pillow>=10.0.0",
        "ewmh>=0.1.6",
        "python-xlib>=0.33",
        "Jinja2>=3.1.0",
        "click>=8.1.0",
        "schedule>=1.2.0",
        "python-daemon>=3.0.0",
    ],
    extras_require={
        "support-llm": ["anthropic>=0.40.0"],
    },
    entry_points={
        "console_scripts": ["pixel=cli:main"],
    },
    python_requires=">=3.11",
)
