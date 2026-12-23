# Desktop Excel run

Microsoft Excel 16.0 build 20625 (EXCEL.EXE 16.0.20625.20254), Windows (64-bit) NT 10.00. A new, invisible instance: `AutomationSecurity=3` (macros force-disabled), alerts and events off. 0 Excel processes were already running and were not touched.

**Normal open, read-only:** 48/48 files opened; 0 showed `[Repaired]`; 0 raised an error.

| Set | File | Opened | Repaired | Error | Pivots | ms |
|---|---|---|---|---|---|---|
| excel | E01_pivot_cache_marker.xlsx | True | False |  | 1 | 1491 |
| excel | EC01_pivot_clean.xlsx | True | False |  | 1 | 187 |
| fixtures | C01_clean_basic.xlsx | True | False |  | 0 | 78 |
| fixtures | C02_clean_decoys.xlsx | True | False |  | 0 | 80 |
| fixtures | C03_clean_structures.xlsx | True | False |  | 1 | 149 |
| fixtures | C04_clean_image_gap.xlsx | True | False |  | 0 | 66 |
| fixtures | L01_shared_string.xlsx | True | False |  | 0 | 72 |
| fixtures | L02_inline_string.xlsx | True | False |  | 0 | 75 |
| fixtures | L03_number_leading_zero.xlsx | True | False |  | 0 | 75 |
| fixtures | L04_date_serial.xlsx | True | False |  | 0 | 111 |
| fixtures | L05_rich_text_split.xlsx | True | False |  | 0 | 74 |
| fixtures | L06_xml_escaped.xlsx | True | False |  | 0 | 73 |
| fixtures | L07_fullwidth_digits.xlsx | True | False |  | 0 | 69 |
| fixtures | L08_hidden_sheet.xlsx | True | False |  | 0 | 69 |
| fixtures | L09_very_hidden_sheet.xlsx | True | False |  | 0 | 69 |
| fixtures | L10_hidden_row.xlsx | True | False |  | 0 | 70 |
| fixtures | L11_hidden_column.xlsx | True | False |  | 0 | 65 |
| fixtures | L12_comment.xlsx | True | False |  | 0 | 69 |
| fixtures | L13_formula_text.xlsx | True | False |  | 0 | 65 |
| fixtures | L14_formula_cache.xlsx | True | False |  | 0 | 93 |
| fixtures | L15_pivot_shared_item.xlsx | True | False |  | 1 | 83 |
| fixtures | L16_pivot_record_number.xlsx | True | False |  | 1 | 80 |
| fixtures | L17_orphan_shared_string.xlsx | True | False |  | 0 | 64 |
| fixtures | L18_defined_name.xlsx | True | False |  | 0 | 67 |
| fixtures | L19_document_property.xlsx | True | False |  | 0 | 80 |
| fixtures | L20_sheet_name.xlsx | True | False |  | 0 | 77 |
| heldout | H01_visible_cell.xlsx | True | False |  | 0 | 93 |
| heldout | H02_number_leading_zero.xlsx | True | False |  | 0 | 65 |
| heldout | H03_date.xlsx | True | False |  | 0 | 71 |
| heldout | H04_hidden_sheet.xlsx | True | False |  | 0 | 93 |
| heldout | H05_very_hidden_sheet.xlsx | True | False |  | 0 | 71 |
| heldout | H06_hidden_row.xlsx | True | False |  | 0 | 80 |
| heldout | H07_hidden_column.xlsx | True | False |  | 0 | 83 |
| heldout | H08_comment.xlsx | True | False |  | 0 | 77 |
| heldout | H09_formula_text.xlsx | True | False |  | 0 | 88 |
| heldout | H10_defined_name.xlsx | True | False |  | 0 | 71 |
| heldout | H11_keywords_property.xlsx | True | False |  | 0 | 88 |
| heldout | H12_sheet_title.xlsx | True | False |  | 0 | 72 |
| heldout | H13_rich_text_split.xlsx | True | False |  | 0 | 67 |
| heldout | H14_unicode_nfd.xlsx | True | False |  | 0 | 65 |
| heldout | H15_validation_prompt.xlsx | True | False |  | 0 | 73 |
| heldout | H16_page_header.xlsx | True | False |  | 0 | 65 |
| heldout | H17_number_format_literal.xlsx | True | False |  | 0 | 66 |
| heldout | H18_table_header.xlsx | True | False |  | 0 | 82 |
| heldout | H19_digits_with_spaces.xlsx | True | False |  | 0 | 93 |
| heldout | H20_lowercase.xlsx | True | False |  | 0 | 84 |
| heldout | HC01_clean_structures.xlsx | True | False |  | 0 | 89 |
| heldout | HC02_clean_decoys.xlsx | True | False |  | 0 | 72 |
| calibration | X01_bad_shared_string_index.xlsx | False |  | COMException at open (0x800A03EC) |  | 55 |

## PivotTable workbooks

### E01_pivot_cache_marker.xlsx

- Total Units before / after refresh: 107 / 107
- Marker among the Note field's items: before refresh True, after refresh False, after refresh with MissingItemsLimit=None False
- Document Inspector (Inspect only; status 0 = nothing found, 1 = issue found, 2 = error; a structural warning, not value detection):

  - Custom XML Data: status 0
  - Headers and Footers: status 0
  - Hidden Rows and Columns: status 0
  - Hidden Worksheets: status 0
  - Invisible Content: status 0

### EC01_pivot_clean.xlsx

- Total Units before / after refresh: 107 / 107
- Marker among the Note field's items: before refresh False, after refresh False, after refresh with MissingItemsLimit=None False
- Document Inspector (Inspect only; status 0 = nothing found, 1 = issue found, 2 = error; a structural warning, not value detection):

  - Custom XML Data: status 0
  - Headers and Footers: status 0
  - Hidden Rows and Columns: status 0
  - Hidden Worksheets: status 0
  - Invisible Content: status 0

## Copies saved by Excel after refresh, checked by the LeakBench verifier

| Copy | Verdict | Findings | Not inspected | Parts with marker bytes |
|---|---|---|---|---|
| refresh-default_E01_pivot_cache_marker.xlsx | INCOMPLETE | none | xl/printerSettings/printerSettings1.bin, xl/printerSettings/printerSettings2.bin | none |
| refresh-default_EC01_pivot_clean.xlsx | INCOMPLETE | none | xl/printerSettings/printerSettings1.bin, xl/printerSettings/printerSettings2.bin | none |
| refresh-missing-none_E01_pivot_cache_marker.xlsx | INCOMPLETE | none | xl/printerSettings/printerSettings1.bin, xl/printerSettings/printerSettings2.bin | none |
| refresh-missing-none_EC01_pivot_clean.xlsx | INCOMPLETE | none | xl/printerSettings/printerSettings1.bin, xl/printerSettings/printerSettings2.bin | none |

## Notes

- Files were opened read-only in a new Excel instance with macros force-disabled and closed without saving.
- Fixtures with opaque binary parts (L21, M10) and every valid_xlsx=false fixture were not offered to Excel.
- The calibration file is a benign copy of C01 with one shared-string index out of range.
- after_refresh_copies were saved by Excel with SaveCopyAs after an in-memory refresh; they stay in out/ and are not committed (Excel added printer-settings parts to them).
- Workbook.DocumentInspectors exposed 5 modules in this Excel build; the PivotTable/cached-data module of the Document Inspector dialog was not among them, so it was not run.
