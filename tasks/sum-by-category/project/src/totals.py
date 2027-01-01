"""Print the sum of the values per category. Usage: python3 src/totals.py items.csv"""

import csv
import sys


def totals(lines):
    result = {}
    for row in csv.DictReader(lines):
        category = row["category"].strip()
        result[category] = result.get(category, 0) + int(row["value"])
    return result


if __name__ == "__main__":
    with open(sys.argv[1], newline="") as f:
        for category, value in sorted(totals(f).items()):
            print(f"{category}: {value}")
