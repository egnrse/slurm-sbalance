# slurm-sbalance
`sbalance` is a Slurm utility for checking account balance. The utility calculates the remaining *service units* or *SU* left in the account/user. 

## Prerequisites
*  Slurm with Accounting enabled (see [slurm docs](https://slurm.schedmd.com/accounting.html)

Currently `sbalance` has been tested with: 
* Python 3.13
* Slurm 26.05

## Usage
```
usage: sbalance [-h] [-V] [-k] [-m] [-v]

Query slurm account balance.

optional arguments:
  -h, --help     show this help message and exit
  -V, --version  show program's version number and exit
  -k             show output in kSU (1,000 SU)
  -m             show output in MSU (1,000,000 SU)
  -v, --verbose  verbose mode (multiple -v's increase verbosity)

```

## Setting up Slurm
`sbalance` currently support following setup:
- balance is limited per account (default)
- account limit is set through QoS with `GrpTRESMins` and `NoDecay` flag
OR
- balance is limited per user
- user limit is set through QoS with `GrpTRESMins` and `NoDecay` flag
- each user must have their seperate qos

Following is an example of the first setup:

Creating account `tutorial` and QoS `test` with billing balance of 1000000
```
sacctmgr add qos test set GrpTRESMins=billing=1000000 Flags=NoDecay 
sacctmgr add account tutorial set QoS=test DefaultQoS=test
```

Add `test` user to account `tutorial`
```
sacctmgr add user test set Account=tutorial
```

Checking balance for `test` user
```
[test@localhost ~]$ sbalance 
Account balances for user: test
tutorial:
	Allocation:               1000000.00 SU
	Remaining Balance:         991896.00 SU ( 99.19%)
	Used:                        8104.00 SU
```
