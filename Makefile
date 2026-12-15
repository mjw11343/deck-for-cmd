PREFIX ?= /usr
VERSION := 0.2.0

.PHONY: test deb clean

test:
	python3 -m unittest discover -s tests -v

deb:
	chmod +x packaging/build-deb.sh
	./packaging/build-deb.sh

clean:
	rm -rf build __pycache__ */__pycache__
