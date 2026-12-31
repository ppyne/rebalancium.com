// SPDX-License-Identifier: BSD-3-Clause
// Isolated in-memory chain only. No RPC, wallet secrets or public deployment.
const assert = require('node:assert/strict');
const { test, before, after } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const solc = require('solc');
const ganache = require('ganache');
const { ethers } = require('ethers');

const U = 10n ** 6n;
const S = 10n ** 18n;
const OFFSET = 10n ** 12n;
const ceilDiv = (a, b) => (a + b - 1n) / b;
const send = async (tx) => (await tx).wait();
const files = ['RUSDCVault.sol', 'mocks/MockUSDC.sol'];
let artifacts, chain, provider, alice, bob, carol, a, b, c;

before(async () => {
  assert.match(solc.version(), /^0\.8\.24\+/);
  const input = {
    language: 'Solidity',
    sources: Object.fromEntries(files.map(f => [f, {content: fs.readFileSync(path.join(__dirname, f), 'utf8')}])),
    settings: {optimizer: {enabled: false}, evmVersion: 'paris', outputSelection: {'*': {'*': ['abi', 'evm.bytecode.object']}}}
  };
  const output = JSON.parse(solc.compile(JSON.stringify(input), {import: name => {
    if (!name.startsWith('@openzeppelin/contracts/')) return {error: 'Unexpected import: ' + name};
    return {contents: fs.readFileSync(require.resolve(name), 'utf8')};
  }}));
  assert.deepEqual((output.errors || []).filter(e => e.severity === 'error'), []);
  artifacts = output.contracts;
  chain = ganache.provider({logging: {quiet: true}, chain: {chainId: 84532}, wallet: {deterministic: true}});
  provider = new ethers.BrowserProvider(chain);
  provider.pollingInterval = 10;
  [alice, bob, carol] = await Promise.all([0, 1, 2].map(n => provider.getSigner(n)));
  [a, b, c] = await Promise.all([alice, bob, carol].map(s => s.getAddress()));
});
after(async () => { if (provider) provider.destroy(); if (chain) await chain.disconnect(); });

function factory(file, contract, signer = alice) {
  const artifact = artifacts[file][contract];
  return new ethers.ContractFactory(artifact.abi, artifact.evm.bytecode.object, signer);
}
async function fixture() {
  const token = await factory('mocks/MockUSDC.sol', 'MockUSDC').deploy(6);
  await token.waitForDeployment();
  const vault = await factory('RUSDCVault.sol', 'RUSDCVault').deploy(await token.getAddress());
  await vault.waitForDeployment();
  const v = await vault.getAddress();
  for (const [signer, address] of [[alice, a], [bob, b], [carol, c]]) {
    await send(token.mint(address, 1000n * U));
    await send(token.connect(signer).approve(v, ethers.MaxUint256));
  }
  return {token, vault, v};
}
function event(receipt, vault, name) {
  const events = receipt.logs.filter(l => l.address.toLowerCase() === vault.target.toLowerCase())
    .map(l => vault.interface.parseLog(l));
  return events.find(e => e.name === name).args;
}

test('validates the asset and exposes ERC-4626 metadata and initial conversion', async () => {
  const {token, vault} = await fixture();
  const vf = factory('RUSDCVault.sol', 'RUSDCVault');
  await assert.rejects(vf.deploy(ethers.ZeroAddress));
  await assert.rejects(vf.deploy(a));
  const invalid = await factory('mocks/MockUSDC.sol', 'MockUSDC').deploy(18);
  await invalid.waitForDeployment();
  await assert.rejects(vf.deploy(await invalid.getAddress()));
  assert.equal(await vault.asset(), await token.getAddress());
  assert.equal(await vault.symbol(), 'rUSDC');
  assert.equal(await vault.name(), 'Rebalancium Treasury USDC');
  assert.equal(await vault.decimals(), 18n);
  assert.equal(await vault.totalAssets(), 0n);
  assert.equal(await vault.totalSupply(), 0n);
  assert.equal(await vault.convertToShares(U), S);
  assert.equal(await vault.convertToAssets(S), U);
  assert.equal(await vault.maxWithdraw(a), 0n);
  assert.equal(await vault.maxRedeem(a), 0n);
  assert.equal(await vault.maxDeposit(a), ethers.MaxUint256);
  assert.equal(await vault.maxMint(a), ethers.MaxUint256);
});

test('deposit, mint, withdraw and redeem agree with previews, balances and events', async () => {
  const {token, vault, v} = await fixture();
  const assets = 100n * U, shares = 100n * S;
  assert.equal(await vault.previewDeposit(assets), shares);
  assert.equal(await vault.deposit.staticCall(assets, a), shares);
  let receipt = await send(vault.deposit(assets, a));
  assert.deepEqual([...event(receipt, vault, 'Deposit')], [a, a, assets, shares]);
  assert.equal(await token.balanceOf(a), 900n * U);
  assert.equal(await token.balanceOf(v), assets);
  assert.equal(await vault.balanceOf(a), shares);
  const more = 25n * S;
  assert.equal(await vault.previewMint(more), 25n * U);
  assert.equal(await vault.connect(bob).mint.staticCall(more, b), 25n * U);
  await send(vault.connect(bob).mint(more, b));
  assert.equal(await vault.totalSupply(), 125n * S);
  assert.equal(await vault.totalAssets(), 125n * U);
  assert.equal(await vault.previewWithdraw(40n * U), 40n * S);
  assert.equal(await vault.withdraw.staticCall(40n * U, c, a), 40n * S);
  receipt = await send(vault.withdraw(40n * U, c, a));
  assert.deepEqual([...event(receipt, vault, 'Withdraw')], [a, c, a, 40n * U, 40n * S]);
  assert.equal(await vault.balanceOf(a), 60n * S);
  assert.equal(await token.balanceOf(c), 1040n * U);
  assert.equal(await vault.maxWithdraw(a), 60n * U);
  assert.equal(await vault.maxRedeem(a), 60n * S);
  assert.equal(await vault.previewRedeem(60n * S), 60n * U);
  assert.equal(await vault.redeem.staticCall(60n * S, a, a), 60n * U);
  await send(vault.redeem(60n * S, a, a));
  await send(vault.connect(bob).redeem(more, b, b));
  assert.equal(await vault.totalSupply(), 0n);
  assert.equal(await vault.totalAssets(), 0n);
  assert.equal(await token.balanceOf(a), 960n * U);
});

test('share transfers and delegated withdrawals require allowance; no privileged mint', async () => {
  const {token, vault, v} = await fixture();
  await send(token.approve(v, 0));
  await assert.rejects(vault.deposit.staticCall(U, a));
  await assert.rejects(vault.mint.staticCall(S, a));
  await send(token.approve(v, 100n * U));
  await send(vault.deposit(100n * U, a));
  await send(vault.transfer(b, 10n * S));
  await assert.rejects(vault.connect(carol).withdraw.staticCall(U, c, a));
  await assert.rejects(vault.connect(carol).redeem.staticCall(S, c, a));
  await assert.rejects(vault.withdraw.staticCall(91n * U, a, a));
  await assert.rejects(vault.redeem.staticCall(91n * S, a, a));
  await assert.rejects(vault.connect(bob).deposit.staticCall(U, ethers.ZeroAddress));
  await assert.rejects(vault.withdraw.staticCall(U, ethers.ZeroAddress, a));
  await send(vault.approve(c, 5n * S));
  await send(vault.connect(carol).withdraw(5n * U, c, a));
  assert.equal(await vault.allowance(a, c), 0n);
  assert.equal(await vault.balanceOf(a), 85n * S);
  assert.equal(await vault.balanceOf(b), 10n * S);
  assert.equal(await token.balanceOf(c), 1005n * U);
  await assert.rejects(vault.connect(carol).redeem.staticCall(S, c, a));
  await send(vault.connect(bob).redeem(10n * S, b, b));
  assert.equal(await token.balanceOf(b), 1010n * U);
});

test('simulated gain increases asset value, not share balances; later deposits buy at NAV', async () => {
  const {token, vault, v} = await fixture();
  await send(vault.deposit(100n * U, a));
  await send(vault.connect(bob).deposit(200n * U, b));
  // Direct asset inflow models a realized gain, not actual lending yield.
  await send(token.mint(v, 30n * U));
  assert.equal(await vault.totalAssets(), 330n * U);
  assert.equal(await vault.totalSupply(), 300n * S);
  assert.equal(await vault.balanceOf(a), 100n * S);
  assert.equal(await vault.balanceOf(b), 200n * S);
  assert.equal(await vault.convertToAssets(100n * S), 110n * U - 1n);
  assert.equal(await vault.convertToAssets(200n * S), 220n * U - 1n);
  const expected = 110n * U * (300n * S + OFFSET) / (330n * U + 1n);
  assert.equal(await vault.previewDeposit(110n * U), expected);
  await send(vault.connect(carol).deposit(110n * U, c));
  assert.equal(await vault.balanceOf(c), expected);
  const out = await vault.previewRedeem(100n * S);
  await send(vault.redeem(100n * S, a, a));
  assert.equal(await token.balanceOf(a), 900n * U + out);
  assert.equal(await vault.totalAssets(), 440n * U - out);
});

test('rounding follows ERC-4626 floor/ceil directions for all four entry points', async () => {
  const {token, vault, v} = await fixture();
  await send(vault.deposit(7n * U, a));
  await send(token.mint(v, 3n * U + 1n));
  const supply = await vault.totalSupply() + OFFSET;
  const assets = await vault.totalAssets() + 1n;
  for (const amount of [1n, 123456n, U, 2n * U + 7n]) {
    assert.equal(await vault.previewDeposit(amount), amount * supply / assets);
    assert.equal(await vault.previewWithdraw(amount), ceilDiv(amount * supply, assets));
  }
  for (const amount of [1n, OFFSET, S + 3n, 2n * S]) {
    assert.equal(await vault.previewRedeem(amount), amount * assets / supply);
    assert.equal(await vault.previewMint(amount), ceilDiv(amount * assets, supply));
  }
  assert.equal(await vault.previewRedeem(1n), 0n);
  assert.equal(await vault.previewMint(1n), 1n);
});

test('partial and complete simulated losses reduce redemption value without hidden liabilities', async () => {
  const {token, vault, v} = await fixture();
  await send(vault.deposit(100n * U, a));
  await send(vault.connect(bob).deposit(100n * U, b));
  // Only the mock token can burn vault assets, representing an external loss.
  await send(token.burn(v, 50n * U));
  assert.equal(await vault.totalAssets(), 150n * U);
  assert.equal(await vault.maxWithdraw(a), 75n * U);
  assert.equal(await vault.balanceOf(a), 100n * S);
  await assert.rejects(vault.withdraw.staticCall(100n * U, a, a));
  await send(vault.withdraw(75n * U, a, a));
  assert.equal(await vault.totalAssets(), 75n * U);
  await send(token.burn(v, 75n * U));
  // With virtual assets a catastrophic loss can leave conversion dust.
  // It must never permit extraction of more real assets than exist.
  assert.equal(await vault.totalAssets(), 0n);
  await assert.rejects(vault.withdraw.staticCall(U, b, b));
  assert.equal(await token.balanceOf(v), 0n);
  assert.equal(await vault.maxWithdraw(b), 0n);
  assert.equal(await vault.previewRedeem(await vault.balanceOf(b)), 0n);
  await send(vault.connect(bob).redeem(await vault.balanceOf(b), b, b));
  assert.equal(await vault.balanceOf(b), 0n);
});

test('a first-depositor donation attack cannot erase a normal victim deposit', async () => {
  const {token, vault, v} = await fixture();
  await send(vault.deposit(1n, a));
  await send(token.transfer(v, 100n * U));
  const victim = 100n * U;
  const expected = await vault.previewDeposit(victim);
  assert.ok(expected > 0n);
  await send(vault.connect(bob).deposit(victim, b));
  assert.equal(await vault.balanceOf(b), expected);
  const attackerOut = await vault.previewRedeem(await vault.balanceOf(a));
  assert.ok(attackerOut < 100n * U + 1n);
  await send(vault.redeem(await vault.balanceOf(a), a, a));
  const victimOut = await vault.previewRedeem(await vault.balanceOf(b));
  assert.ok(victimOut >= victim - 1n);
  await send(vault.connect(bob).redeem(await vault.balanceOf(b), b, b));
  assert.ok(await token.balanceOf(b) >= 1000n * U - 1n);
});

test('extreme donation cannot silently turn a positive deposit into zero shares', async () => {
  const {token, vault, v} = await fixture();
  await send(token.mint(v, OFFSET * 10n));
  assert.equal(await vault.previewDeposit(1n), 0n);
  const prior = await token.balanceOf(a);
  await assert.rejects(vault.deposit.staticCall(1n, a), e => e.revert?.name === 'ZeroShares');
  assert.equal(await token.balanceOf(a), prior);
  assert.equal(await vault.totalSupply(), 0n);
});
