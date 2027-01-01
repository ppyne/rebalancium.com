CXX ?= g++
FORGE ?= forge
CXXFLAGS ?= -O2 -Wall -Wextra -Wpedantic -std=c++17 -pthread

rebalancium: src/main.cpp src/optimizer.hpp src/walkforward.hpp src/continuous.hpp src/regime.hpp src/risk_metrics.hpp src/portfolio.hpp
	$(CXX) $(CXXFLAGS) -o $@ $<

test: rebalancium
	python3 tests/test.py
	python3 -m unittest discover -s tests -p "test_*.py"


test-contracts:
	@test -f contracts/lib/openzeppelin-contracts/contracts/token/ERC20/extensions/ERC4626.sol || { echo 'Initialize OpenZeppelin: git submodule update --init contracts/lib/openzeppelin-contracts'; exit 1; }
	$(FORGE) test --root contracts

clean:
	rm -f rebalancium

.PHONY: clean test test-contracts
