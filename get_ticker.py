def get_first_ticker():
    # Open the text file containing stock tickers
    with open('stockList.txt', 'r') as file:
        lines = file.readlines()

    # Get the first ticker from the list
    first_ticker = lines[0].strip()

    # Print the selected ticker
    print("Selected Ticker:", first_ticker)

    # Move the first ticker to the end of the list
    lines.append(lines.pop(0))

    # Update the document with the modified list of tickers
    with open('stockList.txt', 'w') as file:
        file.writelines(lines)

    return first_ticker


def get_last_ticker():
    # Open the text file containing stock tickers
    with open('stockList.txt', 'r') as file:
        lines = file.readlines()

    # Get the last ticker from the list
    last_ticker = lines[-1].strip()

    # Print the selected ticker
    print("Selected Ticker (Last):", last_ticker)

    # Move the last ticker to the beginning of the list
    lines.insert(0, lines.pop(-1))

    # Update the document with the modified list of tickers
    with open('stockList.txt', 'w') as file:
        file.writelines(lines)

    return last_ticker
