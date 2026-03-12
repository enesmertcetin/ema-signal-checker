import requests
import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# Binance Futures API'sinden veri çekmek için gerekli URL ve endpoint
BASE_URL = "https://fapi.binance.com"
KLINE_ENDPOINT = "/fapi/v1/klines"

def date_to_timestamp(date_str):
    dt = datetime.datetime.strptime(date_str, "%d/%m/%Y %H.%M")
    return dt

def fetch_data(symbol, interval, start_time, end_time, limit=1000):
    url = f"{BASE_URL}{KLINE_ENDPOINT}?symbol={symbol}&interval={interval}&startTime={int(start_time.timestamp() * 1000)}&endTime={int(end_time.timestamp() * 1000)}&limit={limit}"
    response = requests.get(url)
    if response.status_code != 200:
        with open("error_log.txt", "a") as error_log:
            error_log.write(f"Error fetching data from {url}: {response.text}\n")
        return None
    data = response.json()
    return data if data else None

def get_crypto_data(symbol, interval, start_time, end_time, limit=1000):
    all_data = []
    current_start_time = start_time

    while current_start_time < end_time:
        data = fetch_data(symbol, interval, current_start_time, end_time, limit)
        if not data:
            break
        all_data.extend(data)
        current_start_time = datetime.datetime.fromtimestamp(data[-1][0] / 1000)
        current_start_time += datetime.timedelta(minutes=1)  # Overlapping data avoidance

    return all_data

def calculate_ema(data, period):
    closes = [float(entry[4]) for entry in data]
    ema = []
    k = 2 / (period + 1)

    # İlk EMA değeri için SMA kullan
    sma = sum(closes[:period]) / period
    ema.append(sma)

    # EMA hesaplaması
    for close in closes[period:]:
        ema_value = (close - ema[-1]) * k + ema[-1]
        ema.append(ema_value)

    return ema[-1]


def process_signal(line):
    parts = line.strip().split(" | ")
    entry_date_str = parts[1].split(" : ")[1]
    entry_timestamp = date_to_timestamp(entry_date_str)
    sl_triggered = "SL GELDİ" in line
    tp_type = None
    if "DİREKT TP" in line:
        tp_type = "direct"
    elif "1.ORTALAMADAN SONRA TP" in line:
        tp_type = "first_avg"
    elif "2.ORTALAMADAN SONRA TP" in line:
        tp_type = "second_avg"

    try:
        # Giriş tarihindeki Bitcoin fiyatını al
        bitcoin_price_data = fetch_data("BTCUSDT", "1m", entry_timestamp, entry_timestamp + datetime.timedelta(minutes=1), limit=1)
        if not bitcoin_price_data:
            raise Exception("Bitcoin price data not available")
        bitcoin_price = float(bitcoin_price_data[0][4])

        # 50 EMA 1 saatlik kontrolü
        start_timestamp = entry_timestamp - datetime.timedelta(hours=50)
        end_timestamp = entry_timestamp
        hourly_data = get_crypto_data("BTCUSDT", "15m", start_timestamp, end_timestamp)
        if len(hourly_data) < 50:
            raise Exception("Yeterli 1 saatlik veri yok")
        fifty_hour_ema = calculate_ema(hourly_data, 50)

        # 100 EMA 1 saatlik kontrolü
        start_timestamp = entry_timestamp - datetime.timedelta(hours=100)
        end_timestamp = entry_timestamp
        hourly_data = get_crypto_data("BTCUSDT", "15m", start_timestamp, end_timestamp)
        if len(hourly_data) < 100:
            raise Exception("Yeterli 1 saatlik veri yok")
        hundred_hour_ema = calculate_ema(hourly_data, 100)

        # EMA değerlerini Bitcoin fiyatı ile karşılaştırma
        fifty_hour_status = bitcoin_price > fifty_hour_ema
        hundred_hour_status = bitcoin_price > hundred_hour_ema

        results = {
            "line": line,
            "fifty_hour_status": fifty_hour_status,
            "hundred_hour_status": hundred_hour_status,
            "fifty_hour_ema": fifty_hour_ema,
            "hundred_hour_ema": hundred_hour_ema,
            "tp_type": tp_type,
            "sl_triggered": sl_triggered
        }
        return results

    except Exception as e:
        with open("error_log.txt", "a") as error_log:
            error_log.write(f"Error processing signal {line.strip()}: {str(e)}\n")
        return {
            "line": line,
            "error": str(e)
        }

def process_signals(input_file, output1_file, output2_file, output3_file):
    output1_total_trades = 0
    output1_entered_trades = 0
    output1_sl = 0
    output1_direct_tp = 0
    output1_first_avg_tp = 0
    output1_second_avg_tp = 0

    output2_total_trades = 0
    output2_entered_trades = 0
    output2_sl = 0
    output2_direct_tp = 0
    output2_first_avg_tp = 0
    output2_second_avg_tp = 0

    output3_total_trades = 0
    output3_entered_trades = 0
    output3_sl = 0
    output3_direct_tp = 0
    output3_first_avg_tp = 0
    output3_second_avg_tp = 0

    with open(input_file, "r", encoding="utf-8") as infile:
        lines = infile.readlines()

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(process_signal, line) for line in lines]
        
        with open(output1_file, "w", encoding="utf-8") as outfile1, \
             open(output2_file, "w", encoding="utf-8") as outfile2, \
             open(output3_file, "w", encoding="utf-8") as outfile3:
            
            for future in as_completed(futures):
                result = future.result()
                
                if "error" in result:
                    error_line = f"{result['line'].strip()} | Hata: {result['error']}"
                    outfile1.write(error_line + "\n")
                    outfile2.write(error_line + "\n")
                    outfile3.write(error_line + "\n")
                    print(error_line)
                    continue
                
                line = result["line"]
                fifty_hour_status = result["fifty_hour_status"]
                hundred_hour_status = result["hundred_hour_status"]
                fifty_hour_ema = result["fifty_hour_ema"]
                hundred_hour_ema = result["hundred_hour_ema"]
                tp_type = result["tp_type"]
                sl_triggered = result["sl_triggered"]
                
                # Kombinasyon 1: Sadece 50 EMA üstünde
                output1_total_trades += 1
                if fifty_hour_status:
                    output1_entered_trades += 1
                    if sl_triggered:
                        output1_sl += 1
                    if tp_type == "direct":
                        output1_direct_tp += 1
                    elif tp_type == "first_avg":
                        output1_first_avg_tp += 1
                    elif tp_type == "second_avg":
                        output1_second_avg_tp += 1
                    output1_line = f"{line.strip()} | 50 EMA: {'ÜSTÜNDE' if fifty_hour_status else 'ALTINDA'} ({fifty_hour_ema}) | 100 EMA: {'ÜSTÜNDE' if hundred_hour_status else 'ALTINDA'} ({hundred_hour_ema}) | Girildi"
                else:
                    output1_line = f"{line.strip()} | 50 EMA: {'ÜSTÜNDE' if fifty_hour_status else 'ALTINDA'} ({fifty_hour_ema}) | 100 EMA: {'ÜSTÜNDE' if hundred_hour_status else 'ALTINDA'} ({hundred_hour_ema}) | Girilmedi"
                outfile1.write(output1_line + "\n")
                print(output1_line)

                # Kombinasyon 2: Sadece 100 EMA üstünde
                output2_total_trades += 1
                if hundred_hour_status:
                    output2_entered_trades += 1
                    if sl_triggered:
                        output2_sl += 1
                    if tp_type == "direct":
                        output2_direct_tp += 1
                    elif tp_type == "first_avg":
                        output2_first_avg_tp += 1
                    elif tp_type == "second_avg":
                        output2_second_avg_tp += 1
                    output2_line = f"{line.strip()} | 50 EMA: {'ÜSTÜNDE' if fifty_hour_status else 'ALTINDA'} ({fifty_hour_ema}) | 100 EMA: {'ÜSTÜNDE' if hundred_hour_status else 'ALTINDA'} ({hundred_hour_ema}) | Girildi"
                else:
                    output2_line = f"{line.strip()} | 50 EMA: {'ÜSTÜNDE' if fifty_hour_status else 'ALTINDA'} ({fifty_hour_ema}) | 100 EMA: {'ÜSTÜNDE' if hundred_hour_status else 'ALTINDA'} ({hundred_hour_ema}) | Girilmedi"
                outfile2.write(output2_line + "\n")
                print(output2_line)

                # Kombinasyon 3: Hem 50 EMA hem de 100 EMA üstünde
                output3_total_trades += 1
                if fifty_hour_status and hundred_hour_status:
                    output3_entered_trades += 1
                    if sl_triggered:
                        output3_sl += 1
                    if tp_type == "direct":
                        output3_direct_tp += 1
                    elif tp_type == "first_avg":
                        output3_first_avg_tp += 1
                    elif tp_type == "second_avg":
                        output3_second_avg_tp += 1
                    output3_line = f"{line.strip()} | 50 EMA: {'ÜSTÜNDE' if fifty_hour_status else 'ALTINDA'} ({fifty_hour_ema}) | 100 EMA: {'ÜSTÜNDE' if hundred_hour_status else 'ALTINDA'} ({hundred_hour_ema}) | Girildi"
                else:
                    output3_line = f"{line.strip()} | 50 EMA: {'ÜSTÜNDE' if fifty_hour_status else 'ALTINDA'} ({fifty_hour_ema}) | 100 EMA: {'ÜSTÜNDE' if hundred_hour_status else 'ALTINDA'} ({hundred_hour_ema}) | Girilmedi"
                outfile3.write(output3_line + "\n")
                print(output3_line)
            
            # Toplamları dosyalara yaz
            outfile1.write(f"\nTOPLAM İŞLEM SAYISI: {output1_total_trades}\n")
            outfile1.write(f"TOPLAM GİRİLEN İŞLEM: {output1_entered_trades}\n")
            outfile1.write(f"GİRİLEN İŞLEMLERDE TOPLAM SL SAYISI: {output1_sl}\n")
            outfile1.write(f"GİRİLEN İŞLEMLERDE DİREKT TP SAYISI: {output1_direct_tp}\n")
            outfile1.write(f"GİRİLEN İŞLEMLERDE 1.ORTALAMADAN SONRA TP SAYISI: {output1_first_avg_tp}\n")
            outfile1.write(f"GİRİLEN İŞLEMLERDE 2.ORTALAMADAN SONRA TP SAYISI: {output1_second_avg_tp}\n")

            outfile2.write(f"\nTOPLAM İŞLEM SAYISI: {output2_total_trades}\n")
            outfile2.write(f"TOPLAM GİRİLEN İŞLEM: {output2_entered_trades}\n")
            outfile2.write(f"GİRİLEN İŞLEMLERDE TOPLAM SL SAYISI: {output2_sl}\n")
            outfile2.write(f"GİRİLEN İŞLEMLERDE DİREKT TP SAYISI: {output2_direct_tp}\n")
            outfile2.write(f"GİRİLEN İŞLEMLERDE 1.ORTALAMADAN SONRA TP SAYISI: {output2_first_avg_tp}\n")
            outfile2.write(f"GİRİLEN İŞLEMLERDE 2.ORTALAMADAN SONRA TP SAYISI: {output2_second_avg_tp}\n")

            outfile3.write(f"\nTOPLAM İŞLEM SAYISI: {output3_total_trades}\n")
            outfile3.write(f"TOPLAM GİRİLEN İŞLEM: {output3_entered_trades}\n")
            outfile3.write(f"GİRİLEN İŞLEMLERDE TOPLAM SL SAYISI: {output3_sl}\n")
            outfile3.write(f"GİRİLEN İŞLEMLERDE DİREKT TP SAYISI: {output3_direct_tp}\n")
            outfile3.write(f"GİRİLEN İŞLEMLERDE 1.ORTALAMADAN SONRA TP SAYISI: {output3_first_avg_tp}\n")
            outfile3.write(f"GİRİLEN İŞLEMLERDE 2.ORTALAMADAN SONRA TP SAYISI: {output3_second_avg_tp}\n")


# Dosya yolları
input_file = "input.txt"
output1_file = "Sadece-50EMA-Üstünde.txt"
output2_file = "Sadece-100EMA-Üstünde.txt"
output3_file = "Hem-50EMA-Hem-100EMA-Üstünde.txt"

# İşlem sinyallerini işleyip sonuçları yaz
process_signals(input_file, output1_file, output2_file, output3_file)
