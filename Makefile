.DEFAULT: build

.PHONY: build
build: pyproject.toml sbalance/sbalance.py
	python -m build

.PHONY: dist
dist: 
	twine upload dist/*

.PHONY: test-dist
test-dist:
	twine upload --repository-url https://test.pypi.org/legacy/ dist/*

.PHONY: clean
clean:
	rm -rf dist
	rm -rf build
	rm -rf *.egg-info
