"""Build the local Chinese-to-English search index from the installed ECDICT DB."""
import argparse
import json
from ecdict_data import build_chinese_index
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database')
    parser.add_argument('destination')
    args = parser.parse_args()
    print(json.dumps(build_chinese_index(args.database, args.destination)))
