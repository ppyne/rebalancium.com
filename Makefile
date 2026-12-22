CXX ?= g++
CXXFLAGS ?= -O2 -Wall -Wextra -Wpedantic -std=c++17

rebalancium: src/main.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

test: rebalancium
	python3 tests/test.py
	python3 -m unittest discover -s tests -p test_fetch.py

clean:
	rm -f rebalancium

.PHONY: clean test
