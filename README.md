# slurm-sbalance
`sbalance` is a Slurm utility for checking account balance. The utility calculates the remaining *service units* or *SU* left in the account/user. 

```sh
# show your usage
sbalance
```
see `sbalance -h` for all supported options

## Setup
### Prerequisites

*  Slurm with Accounting enabled (see [slurm docs](https://slurm.schedmd.com/accounting.html))

Currently `sbalance` has been tested with: 
* Python 3.13
* Slurm 26.05

### Install

Just clone the repo, cd into it and install the package:
```sh
git clone https://hellogitty.par.tuwien.ac.at/sysadmin/slurm-sbalance.git
cd slurm-sbalance
# install it locally
pip install -U .
# or install it globally
#pipx install --global -U .
```

Optionally add a [config file](./config.yaml) in `/etc/sbalance/config.yaml`.

### Setting up Slurm
`sbalance` currently supports the following setups:
- Account QOS
    - balance is limited per account (default)
    - account limit is set through QOS with `GrpTRESMins` and `NoDecay` flag
- User QOS
    - balance is limited per user
    - user limit is set through QOS with `GrpTRESMins` and `NoDecay` flag
    - each user must have their seperate qos

#### Account QOS
Following is an example of the first setup.

Create a QOS `test` with a billing balance of `10000` and an account `tutorial` using this QOS.
```sh
sacctmgr add qos test set GrpTRESMins=billing=10000 Flags=NoDecay 
sacctmgr add account tutorial set QoS=test DefaultQoS=test
```

Add a user `test` to the account `tutorial`.
```sh
sacctmgr add user test set Account=tutorial
```

Check the balance for the accounts of user `test` (add `--user test` as another user).
```sh
[test@localhost ~]$ sbalance 

     Account  Description  Allocation(SU)  Remaining(SU)  Remaining(%)
----------------------------------------------------------------------
    tutorial                     10000.00        8000.00         80.00

```

#### User QOS
Add a config file to `/etc/sbalance/config.yaml` with:
```yaml
qos_assign: "User"
```

Create an account `tutorial` to hold our users.
```sh
sacctmgr add account tutorial
```

Add a QOS `test` with a billing balance of `10000` (and the Flag `NoDecay`)
and a `test` user using this QOS.

```sh
sacctmgr add qos test set GrpTRESMins=billing=10000 Flags=NoDecay 
sacctmgr add user test set Account=tutorial QoS=test DefaultQoS=test
```

Check the balance for user `test` (add `--user test` as another user).
```sh
[test@localhost ~]$ sbalance 

        User  Description  Allocation(SU)  Remaining(SU)  Remaining(%)
----------------------------------------------------------------------
        test                     10000.00        9000.00         90.00

```

## Config
For an example config look at [config.yaml](./config.yaml).
