#!/usr/bin/env python
# sbalance: query remaining slurm billing balance

import argparse, getpass, json, math, subprocess, sys

from io import StringIO
from importlib.metadata import version
from pprint import pprint

import pandas as pd

from . import config

from enum import IntEnum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


# CONSTANTS
__version__ = version("slurm-sbalance")

class Verbosity(IntEnum):
    QUIET = -1
    WARN = 0
    DETAIL = 1
    VERBOSE = 2
    DEBUG = 3
DEFAULT_VERBOSITY = Verbosity.WARN

# value for when the allocation size is not set
INF = float('inf')
# value for empty description
DEFAULT_DESCRIPTION = ""

# filter users when no valid qos exists
VALID_USER_LENGTH = 3       # minimum user length
EXCLUDED_USERS = ["root"]   # these users are always excluded

SACCT_COMMAND = 'sacct'
SACCTMGR_COMMAND = 'sacctmgr'
SSHARE_COMMAND = 'sshare'

SACCT_USAGE_SCHEMA: List[Tuple[str, Any]] = [
        ("JobID",      str),
        ("User",       str),
        ("Account",    str),
        ("QOS",        str),
        ("State",      str),
        ("AllocTRES",  str),
        ("ElapsedRaw", "Int64"),  # nullable int
        ("Partition",  str),
        ]
SACCTMGR_QOS_SCHEMA = [
        ("Name",            str),
        ("GrpTRESMINS",     str),
        ("Flags",           str),
        ("Description",     str),
        ]
SACCTMGR_ASSOC_SCHEMA = [
        ("Account",     str),
        ("User",        str),
        ("QOS",         str),
        ("defaultqos",  str),
        ]
SACCTMGR_QOS_NODECAY_FLAG = 'NoDecay'

SACCT_USAGE_FIELDS = [f for f, _ in SACCT_USAGE_SCHEMA]
SACCTMGR_QOS_FIELDS = [f for f, _ in SACCTMGR_QOS_SCHEMA]
SACCTMGR_ASSOC_FIELDS = [f for f,_ in SACCTMGR_ASSOC_SCHEMA]
SACCT_USAGE_DTYPES = {name: dtype for  name, dtype in SACCT_USAGE_SCHEMA}
SACCTMGR_QOS_DTYPES = {name: dtype for name, dtype in SACCTMGR_QOS_SCHEMA}
SACCTMGR_ASSOC_DTYPES = {name: dtype for name, dtype in SACCTMGR_ASSOC_SCHEMA}

# silent verbose printing (used as a save default)
def _quiet_print(*a: Any, level: Verbosity) -> None:
    pass
__verbose_print: Callable[..., None] = _quiet_print


# FUNCTIONS

# handle cli arguments
def parse_args() -> argparse.Namespace:
    try:
        slurm_version = str(subprocess.check_output([SSHARE_COMMAND, '--version']).decode())
    except Exception:
        slurm_version = "unknown"

    parser = argparse.ArgumentParser(prog='sbalance', description='Query slurm account balance.')

    parser.add_argument('-d','--detail', action='store_true', help="display SU usage per users")
    parser.add_argument('-u', '--user', action='store', help="show a specific user")
    parser.add_argument('-a', '--all', dest="show_all", action='store_true', help="show all users/accounts")
    parser.add_argument('-S', '--start', action='store', help="starting date")
    parser.add_argument('-o', '--output', action='store', help="output file")
    parser.add_argument('--config', action='store', help="config file (yaml)")
    
    format_parser = parser.add_argument_group('format', 'Change the output formating.')
    format_parser.add_argument('-t', '--table', action='store_const', dest='format', const='table', help="print output as table (default)")
    format_parser.add_argument('-c', '--csv', action='store_const', dest='format', const='csv', help="print output as csv")
    format_parser.add_argument('-j', '--json', action='store_const', dest='format', const='json', help="print output as json")
    format_parser.add_argument('-k', action='store_const', dest='unit', const='k', help="show using kSU (1,000 SU)")
    format_parser.add_argument('-m', action='store_const', dest='unit', const='M', help="show using MSU (1,000,000 SU)")
    
    parser.add_argument('-v', '--verbose', action='count', default=DEFAULT_VERBOSITY, help="verbose mode (multiple -v's increase verbosity)")
    parser.add_argument('-q', '--quiet', action='store_const', dest='verbose', const=-1, help="quiet output")

    version_string = "sbalance " + __version__ + " (with " + slurm_version.strip() + ")"
    parser.add_argument(
        '-V', '--version', action='version', version=version_string)

    return parser.parse_args()

# verbose printing (logging)
def setup_verbose_print(verbose: Verbosity) -> None:
    global __verbose_print
    if not verbose:
        verbose = DEFAULT_VERBOSITY
    def verbose_print(msg: Any, level: Verbosity) -> None:
        if level <= verbose:
            pprint(msg)
    if verbose == Verbosity.QUIET:
        __verbose_print = _quiet_print
    else:
        __verbose_print = verbose_print

# subprocess helper (returns stdout)
def run_cmd(cmd: Sequence[str]) -> str:
    __verbose_print("running cmd: "+" ".join(cmd), level=Verbosity.VERBOSE)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stderr:
        __verbose_print("Command stderr: "+ proc.stderr.strip(), level=Verbosity.DETAIL)
    return proc.stdout


# slurm functions

# fetch a list of (all) qos
# (apply some formating and filtering)
def fetch_slurm_qos() -> pd.DataFrame:
    qos_cmd = [
            SACCTMGR_COMMAND,
            'show','qos',
            '-P',
            'format=' + ','.join(SACCTMGR_QOS_FIELDS)
    ]
    qos_output_raw = run_cmd(qos_cmd)
    qos = pd.read_csv(StringIO(qos_output_raw), sep='|', dtype=SACCTMGR_QOS_DTYPES)
    
    # formating
    qos['GrpTRESMins'] = qos['GrpTRESMins'].apply(lambda tres: {k:int(v) for k,v in (x.split('=') for x in tres.strip().split(','))} if not pd.isnull(tres) else tres)
    qos['Allocation'] = qos['GrpTRESMins'].apply(lambda x: x['billing'] if not pd.isnull(x) else INF)
    
    # remove non-accountable qos
    qos = qos.loc[qos['Flags'] == 'NoDecay']
    __verbose_print("qos: "+str(len(qos)), level=Verbosity.DETAIL)
    __verbose_print(qos, level=Verbosity.DEBUG)
    return qos

# collect qos which are assigned to a user
def fetch_slurm_user_qos(cmd_args: Sequence[str]) -> List[str]:
    assoc_cmd = [
            SACCTMGR_COMMAND,
            "show","assoc",
            "-P",
            "format=" + ",".join(SACCTMGR_ASSOC_FIELDS),
    ]
    assoc_cmd += cmd_args
    assoc_output_raw = run_cmd(assoc_cmd)
    assoc = pd.read_csv(StringIO(assoc_output_raw), sep="|", dtype=SACCTMGR_ASSOC_DTYPES)
    user_qos: List[str] = assoc.loc[assoc['User'].notnull(), 'QOS'].dropna().str.split(',').explode().str.strip().unique().tolist()
    __verbose_print("user_qos: "+str(len(user_qos)), level=Verbosity.DETAIL)
    __verbose_print(user_qos, level=Verbosity.DEBUG)
    return user_qos

# query slurm usage
def fetch_slurm_usage(start_date: str, cmd_args: Sequence[str]) -> pd.DataFrame:
    usage_cmd = [SACCT_COMMAND,
                 '-aPX', '--noconvert',
                 '--format=' + ','.join(SACCT_USAGE_FIELDS),
                 '--start=' + start_date
    ]
    usage_cmd += cmd_args
    usage_output_raw = run_cmd(usage_cmd)
    usage = pd.read_csv(StringIO(usage_output_raw), sep='|', dtype=SACCT_USAGE_DTYPES)
    __verbose_print("usage: ("+str(len(usage))+" entries)", level=Verbosity.DETAIL)
    #__verbose_print(usage_output_raw, level=Verbosity.DEBUG)
    __verbose_print(usage, level=Verbosity.DEBUG)
    return usage

# compute usage (per account/user)
def compute_usage(usage: pd.DataFrame, qos_assign:str, detail:bool=False) -> pd.DataFrame:
    # convert to nicer types
    usage['AllocTRES'] = usage['AllocTRES'].apply(lambda tres: {k:int(v.replace('M','')) for k,v in (x.split('=') for x in tres.strip().split(','))} if not pd.isnull(tres) else {})
    usage['ElapsedRaw'] = usage['ElapsedRaw'].apply(lambda x: x / 60.0 if not pd.isnull(x) else x)
    # calc billing (units*time)
    usage['Billing'] = usage.apply(lambda r: r['AllocTRES'].get(u'billing', 0) * r['ElapsedRaw'] if not pd.isnull(r['AllocTRES']) else 0, axis=1)

    # sum by account (and user)
    if detail:
        grouped_usage = usage.groupby(['Account', 'User'], as_index=False).agg({'Billing':'sum'})
    else:
        grouped_usage = usage.groupby([qos_assign], as_index=False).agg({'Billing':'sum'})
    __verbose_print("grouped usage: ("+str(len(grouped_usage))+" entries)", level=Verbosity.DETAIL)
    __verbose_print(grouped_usage, level=Verbosity.DEBUG)
    return grouped_usage


# rendering
def render_table(result: pd.DataFrame, output:Optional[str]=None) -> None:
    display_df = result

    # align columns and add a separator line
    text_lines = display_df.to_string(index=False, col_space=12).split("\n")
    if text_lines:
        text_lines.insert(1, "-" * len(text_lines[0]))
    text = "\n".join(text_lines) + "\n"

    if output:
        with open(output, "w") as f:
            f.write(text)
    else:
        print()
        print(text, end="")
        print()

def render_csv(result:pd.DataFrame, output:Optional[str]=None) -> None:
    df = result
    if output:
        df.to_csv(output, index=False)
    else:
        print(df.to_csv(index=False), end="")

def render_json(result:pd.DataFrame, output:Optional[str]=None) -> None:
    df = result
    # orient="table" keeps schema; records is simpler for downstream tools
    payload = df.to_json(orient="records")
    if output:
        with open(output, "w") as f:
            f.write(payload)
    else:
        print(payload)



# MAIN
def main() -> int:
    # argument handling
    args = parse_args()  

    setup_verbose_print(args.verbose)
    __verbose_print(args, level=Verbosity.VERBOSE)
    if args.verbose > Verbosity.DEBUG:
        # dont truncate pd tables
        pd.set_option('display.max_rows', None)

    # config
    conf = config.load(args.config or None)
    __verbose_print(conf, level=Verbosity.VERBOSE)

    # set defaults
    start_date = args.start or conf.begin_date
    current_user = args.user or getpass.getuser()
    qos_assign = conf.qos_assign  # "Account" or "User"
    show_user_only = ((qos_assign == "User") or bool(args.user)) and not args.show_all
    output = args.output
    out_format = args.format

    __verbose_print("user: "+current_user, level=Verbosity.DETAIL)

    user_qos_args: List[str] = []
    usage_args: List[str] = []
    if show_user_only:
        user_qos_args += ['Users='+current_user]
        usage_args += ['--user', current_user]

    # fetch slurm data
    qos = fetch_slurm_qos()
    valid_qos = fetch_slurm_user_qos(user_qos_args)
    if len(valid_qos) <= 0:
        __verbose_print("No valid QOS for user. Exiting with empty result.", level=Verbosity.WARN)
    usage = pd.DataFrame()
    if show_user_only:
        # count all qos if there are multiple valid_qos for this user
        # (sacct only allows one qos)
        for q in valid_qos:
            temp_usage_args = usage_args + ['-q', q]
            temp = fetch_slurm_usage(start_date, temp_usage_args)
            usage = pd.concat([usage, temp])
    else:
        usage = fetch_slurm_usage(start_date, usage_args)
    # if there is no usage data, add a dataframe record for each account with 0 usage
    if usage.empty:
        __verbose_print("No usage entry found.", level=Verbosity.WARN)
        usage = pd.concat([usage, pd.DataFrame([{'ElapsedRaw': 0, 'User': current_user, 'Account': current_user, 'AllocTRES': None}])], ignore_index=True)

    grouped_usage = compute_usage(usage, conf.qos_assign, args.detail)

    qos = qos.rename(columns={'Name': conf.qos_assign})

    # merge qos and usage
    result = pd.merge(qos, grouped_usage, on=conf.qos_assign, how='outer', sort=True)
    result = result.drop(columns=['GrpTRESMins', 'Flags'])
    result = result.rename(columns={'Billing': 'Used', 'Descr': 'Description'})
    if args.detail:
        result['User'] = result['User'].fillna('')
    __verbose_print("result:", level=Verbosity.DEBUG)
    __verbose_print(result, level=Verbosity.DEBUG)

    # filter results
    filtered = result.loc[result[conf.qos_assign].isin(valid_qos)]
    if conf.qos_assign == "User" and "User" in result.columns:
        # show user usage even if qos does not exist
        if args.show_all and args.detail:
            # always show the current user
            excluded = EXCLUDED_USERS.copy()
            if current_user in excluded:
                excluded.remove(current_user)
            filtered_user1 = result.loc[result["User"].astype(str).str.len() >= VALID_USER_LENGTH]
            filtered_user = filtered_user1.loc[~filtered_user1["User"].astype(str).isin(excluded)]
        else:
            filtered_user = result.loc[result["User"] == current_user]
        result = pd.concat([filtered, filtered_user]).drop_duplicates()
    else:
        result = filtered
    __verbose_print("result (filtered):", level=Verbosity.DEBUG)
    __verbose_print(result, level=Verbosity.DEBUG)

    # calculate SU fields (round up)
    if args.unit == 'k':
        su_units = 'kSU'
        su_factor = 1.0e-3
    elif args.unit == 'M':
        su_units = 'MSU'
        su_factor = 1.0e-6
    else:
        su_units = 'SU'
        su_factor = 1

    result['Used'] = result['Used'].apply(lambda x: 0 if pd.isnull(x) else int(math.ceil(x)))
    result['Used({})'.format(su_units)] = result['Used'].apply(lambda x: INF if pd.isnull(x) else int(math.ceil(x)) * su_factor)
    result['Allocation({})'.format(su_units)] = result['Allocation'].apply(lambda x: INF if pd.isnull(x) else x * su_factor)
    result['Remaining'] = result.apply(lambda r: (r['Allocation'] - r['Used']), axis=1)
    result['Remaining({})'.format(su_units)] = result['Remaining'].apply(lambda x: INF if pd.isnull(x) else x * su_factor)
    result['Remaining(%)'] = result.apply(lambda r: float(r['Remaining'])/r['Allocation']*100.0,axis=1)
    __verbose_print("result (calc SU):", level=Verbosity.DEBUG)
    __verbose_print(result, level=Verbosity.DEBUG)

    # prepare results
    description_field = "Description"
    result[description_field] = result[description_field].fillna(DEFAULT_DESCRIPTION)
    if args.detail:
        columns = ["Account", "User", "Description", "Allocation({})".format(su_units), "Used({})".format(su_units)]
        result['Allocation'] = pd.to_numeric(result['Allocation'], errors='coerce') # temp fix for stronger pandas typing
        result['Used(%)'] = result.apply(lambda r: float(r['Used'])/r['Allocation']*100,axis=1)
    else:
        columns = [qos_assign, "Description", "Allocation({})".format(su_units), "Remaining({})".format(su_units), "Remaining(%)"]

    pd.options.display.float_format = '{:.2f}'.format
    result = result[columns]

    # show/print results
    __verbose_print(f"format: '{out_format}'", level=Verbosity.VERBOSE)
    if out_format == None or out_format == 'table':
        render_table(result, output)
    elif out_format == 'csv':
        render_csv(result, output)
    elif out_format == 'json':
        render_json(result, output)
    else:
        assert False, f"invalid 'format': '{out_format}', you should not be here"
        pass

    return 0
