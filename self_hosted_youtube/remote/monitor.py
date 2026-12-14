import psutil
import os
import time
import csv

CSV_FIELDS = ["time", "cores", "cpu_percentages", "total_sent_bytes_pernic", "seconds_passed"]

def read_sent_bytes() -> dict[str, dict[str, int]]:
    """Returns nested dictionairy of network io stats per network interface name."""
    sent_bytes = psutil.net_io_counters(pernic=True)
    return {nic: snet._asdict() for nic, snet in sent_bytes.items()}

new_file = not os.path.exists("server.csv")
with open("server.csv", "a", newline="") as file:
    out = csv.writer(file)
    if new_file:
        out.writerow(CSV_FIELDS)

    last_time = time.time()
    while True:
        cpu = psutil.cpu_times_percent(interval=1) # waits 1 second
        print(cpu)
        sent_bytes, now = read_sent_bytes(), time.time()
        out.writerow([
            round(now, 3), psutil.cpu_count(), cpu._asdict(),
            sent_bytes, round(now - last_time, 4),
        ])
        file.flush()
        last_time = now
