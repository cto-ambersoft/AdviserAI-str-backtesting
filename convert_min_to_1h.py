import pandas as pd
from datetime import datetime, timedelta
import os


def convert_minutes_to_hours_detailed(input_file, output_file):
    """
    Преобразует минутные данные в часовые с детальным контролем времени
    """
    # Читаем данные из файла
    df = pd.read_csv(input_file)

    # Преобразуем дату и время в единую колонку datetime
    df['DateTime'] = pd.to_datetime(df['Date'] + ' ' + df['Time'], format='%d.%m.%Y %H:%M:%S')

    # Извлекаем час из времени для группировки
    df['Hour'] = df['DateTime'].dt.hour
    df['DateOnly'] = df['DateTime'].dt.date

    # Группируем по дате и часу
    grouped = df.groupby(['DateOnly', 'Hour'])

    # Создаем список для хранения результатов
    results = []

    for (date, hour), group in grouped:
        if len(group) > 0:
            # Берем дату и время из первой записи группы
            first_record = group.iloc[0]

            # Формируем результат
            result = {
                'Date': first_record['Date'],
                'Time': f"{hour:02d}:00:00",  # Часовая метка
                'Open': group['Open'].iloc[0],
                'High': group['High'].max(),
                'Low': group['Low'].min(),
                'Close': group['Close'].iloc[-1],
                'TotalVolume': group['TotalVolume'].sum()
            }
            results.append(result)

    # Создаем DataFrame из результатов
    result_df = pd.DataFrame(results)

    # Сортируем по дате и времени
    result_df['DateTime'] = pd.to_datetime(result_df['Date'] + ' ' + result_df['Time'],
                                           format='%d.%m.%Y %H:%M:%S')
    result_df = result_df.sort_values('DateTime')
    result_df = result_df.drop('DateTime', axis=1)

    # Сохраняем в файл
    result_df.to_csv(output_file, index=False)
    print(f"Данные сохранены в {output_file}")

    return result_df


# Пример использования с обработкой ошибок
if __name__ == "__main__":
    folder = r"C:\Users\beethowen\Desktop"
    input_file = os.path.join(folder, "BTCUSDT-Minute-Trade.txt")
    output_file = os.path.join(folder, "BTCUSDT-Hover-Trade.txt")



    try:
        print("Начинаю преобразование минутных данных в часовые...")

        # Выберите один из методов:
        # result = convert_minutes_to_hours(input_file, output_file)
        result = convert_minutes_to_hours_detailed(input_file, output_file)

        print("\nПреобразование завершено успешно!")
        print(f"Размер исходных данных: {pd.read_csv(input_file).shape[0]} строк")
        print(f"Размер преобразованных данных: {result.shape[0]} строк")

        print("\nПервые 3 часовые свечи:")
        print(result.head(3))

        print("\nПоследние 3 часовые свечи:")
        print(result.tail(3))

    except FileNotFoundError:
        print(f"Ошибка: Файл '{input_file}' не найден.")
        print("Убедитесь, что файл существует в той же папке, что и скрипт.")
    except pd.errors.EmptyDataError:
        print("Ошибка: Файл пустой или не содержит данных.")
    except Exception as e:
        print(f"Неожиданная ошибка: {e}")
        print("Тип ошибки:", type(e).__name__)