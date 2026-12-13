import csv
import openpyxl

csv_data=[]
with open("sample.csv") as file_object:
    reader=csv.reader(file_object)
    for row in reader:
        csv_data.append(row)

wb=openpyxl.Workbook()
sheet=wb.active
for row in csv_data:
    sheet.append(row)
wb.save("sample.xlsx")

