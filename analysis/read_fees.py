import sys, time
sys.path.insert(0, sys.argv[1])
from evm import *
assert keccak256(b"").hex()=="c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
EX="0x6cd5661646289fb6e65ea5c032310fded797d0a2"
print("checked at", time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), "block", int(rpc("eth_blockNumber",[])["result"],16))
cands=["winFeeRate()","lossFeeRate()","liquidationFeeRate()","tradingPaused()","owner()","paused()","minTradeSize()","minimumTradeSize()","minOpenNotional()","minimumOpenNotional()",
"deadbandDivisor()","jitterDivisor()","deadband()","JITTER_DIVISOR()","DEADBAND_DIVISOR()","bustBuffer()","treasury()","sideBucket()","totalQueued()","queueTotal()","lpBankrollAvailable()","lpBalance()",
"trackedLpUsd()","stakerFeeAccumulator()","devFeeAccumulator()","nextPositionId()","positionCount()","batchExecutor()","priceOracle()","sessionKeyManager()","paperTokenomics()","tokenomics()","staking()","paperStaking()","paper()","marketKeeper()","pauseGuardian()","devFeeRecipient()","queueHead()","queueTail()","queueLength()","minHoldTime()","minHoldSeconds()","minHoldBlocks()","closeCooldown()","openCooldown()","minPositionAge()","maxPositionsPerUser()","maxOpenPositions()","instrumentCount()","numInstruments()","harvest(uint256)"]
for c in cands:
    sel=selector(c)
    res,err=call(EX, sel + ("0"*64 if c.endswith("(uint256)") else ""))
    if err or res in (None,"0x"):
        continue
    v=int(res,16) if len(res)<=66 else None
    print(f"{c:28s} {sel} -> {res[:74]}{'' if v is None else '  = '+str(v)+'  ('+str(v/1e18)+' if 1e18-scaled)'}")
