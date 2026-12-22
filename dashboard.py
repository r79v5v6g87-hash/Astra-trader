
from paper_trading import PaperTrading


def show_dashboard(paper):
    report = paper.report()

    initial = report["initial_capital"]
    current = report["current_capital"]
    profit = report["net_profit"]
    total = report["closed_trades"]
    wins = report["wins"]
    losses = report["losses"]
    win_rate = report["win_rate"]

    print("\n" + "=" * 45)
    print("          ASTRA TRADER AI")
    print("             DASHBOARD")
    print("=" * 45)

    print(f"Initial Capital : ${initial:.2f}")
    print(f"Current Capital : ${current:.2f}")
    print(f"Net Profit/Loss : ${profit:.2f}")
    print("-" * 45)

    print(f"Closed Trades   : {total}")
    print(f"Winning Trades  : {wins}")
    print(f"Losing Trades   : {losses}")
    print(f"Win Rate        : {win_rate:.2f}%")
    print(f"Open Trades     : {report['open_trades']}")

    print("=" * 45)

    if profit > 0:
        print("Account Status: PROFIT")
    elif profit < 0:
        print("Account Status: LOSS")
    else:
        print("Account Status: BREAK EVEN")

    print("=" * 45)


if __name__ == "__main__":
    demo = PaperTrading(capital=20)
    show_dashboard(demo)
