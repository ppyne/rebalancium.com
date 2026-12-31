// Run locally with solc@0.8.24, ethers and ganache. Never connects to a public chain.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const solc = require('solc');
const ganache = require('ganache');
const { ethers } = require('ethers');

(async () => {
  assert.match(solc.version(), /^0\.8\.24\+/);
  const input = {language:'Solidity',sources:{'RUSDC.sol':{content:fs.readFileSync(path.join(__dirname,'RUSDC.sol'),'utf8')}},
    settings:{optimizer:{enabled:false},evmVersion:'paris',outputSelection:{'*':{'*':['abi','evm.bytecode.object']}}}};
  const compiled=JSON.parse(solc.compile(JSON.stringify(input)));
  assert.deepEqual((compiled.errors||[]).filter(e=>e.severity==='error'),[]);
  const artifact=compiled.contracts['RUSDC.sol'].RUSDC;
  const mock=ganache.provider({logging:{quiet:true},chain:{chainId:8453}});
  try {
    const provider=new ethers.BrowserProvider(mock), owner=await provider.getSigner(0), other=await provider.getSigner(1);
    const addr=await owner.getAddress(), foreign=await other.getAddress();
    const factory=new ethers.ContractFactory(artifact.abi,artifact.evm.bytecode.object,owner);
    await assert.rejects(factory.deploy(ethers.ZeroAddress));
    const token=await factory.deploy(addr);await token.waitForDeployment();
    assert.equal(await token.owner(),addr);
    assert.equal(await token.symbol(),'rUSDC');assert.equal(await token.decimals(),6n);
    assert.equal(await token.balanceOf(addr),0n);
    await assert.rejects(token.connect(other).mint(1n));
    await assert.rejects(token.connect(other).burn(1n));
    await assert.rejects(token.mint(0n));
    const mint=await (await token.mint(200_000_000n)).wait();
    const mintEvent=token.interface.parseLog(mint.logs[0]);
    assert.deepEqual([...mintEvent.args],[ethers.ZeroAddress,addr,200_000_000n]);
    assert.equal(await token.totalSupply(),200_000_000n);
    assert.equal(await token.balanceOf(addr),200_000_000n);
    assert.equal(await token.balanceOf(foreign),0n);
    await assert.rejects(token.transfer(foreign,1n));
    await assert.rejects(token.approve(foreign,1n));
    await assert.rejects(token.transferFrom(addr,foreign,1n));
    assert.equal(await token.allowance(addr,foreign),0n);
    await assert.rejects(token.burn(200_000_001n));
    const burn=await (await token.burn(80_000_000n)).wait();
    assert.deepEqual([...token.interface.parseLog(burn.logs[0]).args],[addr,ethers.ZeroAddress,80_000_000n]);
    assert.equal(await token.balanceOf(addr),120_000_000n);
    assert.equal(await token.totalSupply(),120_000_000n);
    console.log('Solidity compilation and local EVM mint/burn, access control, events and non-transferability tests passed.');
  } finally {await mock.disconnect();}
})().catch(err=>{console.error(err);process.exitCode=1;});
