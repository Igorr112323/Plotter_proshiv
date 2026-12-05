import type { DocumentAnalysis } from '../../lib/types';

/** Trimmed real Stage 2 analysis of samples/blank.pdf + samples/filled.pdf (page 7 KRN-2.1). */
export const krnAnalysisFixture: DocumentAnalysis = {
  "analysis_id": "f4d4b23e2e7e",
  "created_at": "2026-12-05T19:49:01.038882Z",
  "mode": "subtract_blank",
  "elapsed_ms": 2604.82,
  "blank_document_id": null,
  "filled_document_id": null,
  "pages": [
    {
      "page_index": 0,
      "width_mm": 210.0157,
      "height_mm": 297.0107,
      "dpi": 200,
      "lines": [
        {
          "id": "p0-line-0",
          "page_index": 0,
          "x0_mm": 56.261,
          "x1_mm": 192.151,
          "y_bottom_mm": 31.1785,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": "Назначение",
          "section_id": "p0-sec-0",
          "row_in_section": 0,
          "is_table_border": false
        },
        {
          "id": "p0-line-1",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 193.04,
          "y_bottom_mm": 36.8935,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-0",
          "row_in_section": 1,
          "is_table_border": false
        },
        {
          "id": "p0-line-2",
          "page_index": 0,
          "x0_mm": 68.707,
          "x1_mm": 194.818,
          "y_bottom_mm": 42.6085,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": "Агрегатирование",
          "section_id": "p0-sec-0",
          "row_in_section": 2,
          "is_table_border": false
        },
        {
          "id": "p0-line-3",
          "page_index": 0,
          "x0_mm": 65.278,
          "x1_mm": 193.929,
          "y_bottom_mm": 176.022,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": "Процесс работы",
          "section_id": "p0-sec-1",
          "row_in_section": 0,
          "is_table_border": false
        },
        {
          "id": "p0-line-4",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 195.58,
          "y_bottom_mm": 181.737,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 1,
          "is_table_border": false
        },
        {
          "id": "p0-line-5",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 195.58,
          "y_bottom_mm": 187.452,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 2,
          "is_table_border": false
        },
        {
          "id": "p0-line-6",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 195.58,
          "y_bottom_mm": 193.04,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 3,
          "is_table_border": false
        },
        {
          "id": "p0-line-7",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 195.58,
          "y_bottom_mm": 198.755,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 4,
          "is_table_border": false
        },
        {
          "id": "p0-line-8",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 195.58,
          "y_bottom_mm": 204.47,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 5,
          "is_table_border": false
        },
        {
          "id": "p0-line-9",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 195.58,
          "y_bottom_mm": 210.058,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 6,
          "is_table_border": false
        },
        {
          "id": "p0-line-10",
          "page_index": 0,
          "x0_mm": 29.972,
          "x1_mm": 178.308,
          "y_bottom_mm": 215.773,
          "source": "hybrid",
          "sources": [
            "underscore",
            "raster"
          ],
          "confidence": 0.99,
          "label_prefix": null,
          "section_id": "p0-sec-1",
          "row_in_section": 7,
          "is_table_border": false
        }
      ],
      "tables": [
        {
          "id": "p0-table-0",
          "page_index": 0,
          "bbox_mm": [
            32.132,
            221.657,
            199.39,
            273.272
          ],
          "source": "hybrid",
          "rows": 2,
          "cols": 2,
          "title": "Регулировки",
          "cells": [
            {
              "id": "p0-table-0-r0c0",
              "table_id": "p0-table-0",
              "row": 0,
              "col": 0,
              "bbox_mm": [
                32.132,
                221.657,
                115.063,
                227.584
              ],
              "is_header": true,
              "header_text": "Что регулируется",
              "virtual_lines": []
            },
            {
              "id": "p0-table-0-r0c1",
              "table_id": "p0-table-0",
              "row": 0,
              "col": 1,
              "bbox_mm": [
                115.063,
                221.657,
                199.39,
                227.584
              ],
              "is_header": true,
              "header_text": "Как регулируется",
              "virtual_lines": []
            },
            {
              "id": "p0-table-0-r1c0",
              "table_id": "p0-table-0",
              "row": 1,
              "col": 0,
              "bbox_mm": [
                32.132,
                227.584,
                115.063,
                273.272
              ],
              "is_header": false,
              "header_text": null,
              "virtual_lines": [
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 232.83,
                  "row_index": 0
                },
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 238.532,
                  "row_index": 1
                },
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 244.235,
                  "row_index": 2
                },
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 249.937,
                  "row_index": 3
                },
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 255.639,
                  "row_index": 4
                },
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 261.342,
                  "row_index": 5
                },
                {
                  "x0_mm": 34.332,
                  "x1_mm": 112.863,
                  "y_bottom_mm": 267.044,
                  "row_index": 6
                }
              ]
            },
            {
              "id": "p0-table-0-r1c1",
              "table_id": "p0-table-0",
              "row": 1,
              "col": 1,
              "bbox_mm": [
                115.063,
                227.584,
                199.39,
                273.272
              ],
              "is_header": false,
              "header_text": null,
              "virtual_lines": [
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 232.83,
                  "row_index": 0
                },
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 238.532,
                  "row_index": 1
                },
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 244.235,
                  "row_index": 2
                },
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 249.937,
                  "row_index": 3
                },
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 255.639,
                  "row_index": 4
                },
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 261.342,
                  "row_index": 5
                },
                {
                  "x0_mm": 117.263,
                  "x1_mm": 197.19,
                  "y_bottom_mm": 267.044,
                  "row_index": 6
                }
              ]
            }
          ]
        }
      ],
      "blocks": [
        {
          "id": "p0-blk-001-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            58.42,
            26.543,
            182.88,
            33.274
          ],
          "line_id": "p0-line-0",
          "cell_id": null,
          "section_id": "p0-sec-0",
          "lines": [
            {
              "bbox_mm": [
                58.42,
                26.543,
                182.88,
                33.274
              ],
              "baseline_y_mm": 30.035,
              "target_line_id": "p0-line-0",
              "float_above_baseline_mm": 1.143
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 18,
          "ink_area_mm2": 114.838,
          "float_above_baseline_mm": 1.143,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-002-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            31.242,
            32.131,
            125.095,
            38.227
          ],
          "line_id": "p0-line-1",
          "cell_id": null,
          "section_id": "p0-sec-0",
          "lines": [
            {
              "bbox_mm": [
                31.242,
                32.131,
                125.095,
                38.227
              ],
              "baseline_y_mm": 35.751,
              "target_line_id": "p0-line-1",
              "float_above_baseline_mm": 1.143
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 13,
          "ink_area_mm2": 80.742,
          "float_above_baseline_mm": 1.143,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-003-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            71.12,
            37.846,
            192.659,
            43.688
          ],
          "line_id": "p0-line-2",
          "cell_id": null,
          "section_id": "p0-sec-0",
          "lines": [
            {
              "bbox_mm": [
                71.12,
                37.846,
                192.659,
                43.688
              ],
              "baseline_y_mm": 41.465,
              "target_line_id": "p0-line-2",
              "float_above_baseline_mm": 1.143
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 12,
          "ink_area_mm2": 95.951,
          "float_above_baseline_mm": 1.143,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-004-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            67.056,
            170.942,
            183.388,
            177.927
          ],
          "line_id": "p0-line-3",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                67.056,
                170.942,
                183.388,
                177.927
              ],
              "baseline_y_mm": 174.942,
              "target_line_id": "p0-line-3",
              "float_above_baseline_mm": 1.08
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 14,
          "ink_area_mm2": 106.564,
          "float_above_baseline_mm": 1.08,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-005-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            31.496,
            176.911,
            190.881,
            183.642
          ],
          "line_id": "p0-line-4",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                31.496,
                176.911,
                190.881,
                183.642
              ],
              "baseline_y_mm": 180.53,
              "target_line_id": "p0-line-4",
              "float_above_baseline_mm": 1.207
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 24,
          "ink_area_mm2": 149.242,
          "float_above_baseline_mm": 1.207,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-006-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            30.48,
            181.991,
            188.976,
            189.357
          ],
          "line_id": "p0-line-5",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                30.48,
                181.991,
                188.976,
                189.357
              ],
              "baseline_y_mm": 186.373,
              "target_line_id": "p0-line-5",
              "float_above_baseline_mm": 1.079
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 29,
          "ink_area_mm2": 151.935,
          "float_above_baseline_mm": 1.079,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-007-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            31.496,
            187.706,
            190.119,
            195.072
          ],
          "line_id": "p0-line-6",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                31.496,
                187.706,
                190.119,
                195.072
              ],
              "baseline_y_mm": 191.96,
              "target_line_id": "p0-line-6",
              "float_above_baseline_mm": 1.08
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 21,
          "ink_area_mm2": 148.951,
          "float_above_baseline_mm": 1.08,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-008-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            31.115,
            193.167,
            190.754,
            200.406
          ],
          "line_id": "p0-line-7",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                31.115,
                193.167,
                190.754,
                200.406
              ],
              "baseline_y_mm": 197.548,
              "target_line_id": "p0-line-7",
              "float_above_baseline_mm": 1.207
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 15,
          "ink_area_mm2": 144.08,
          "float_above_baseline_mm": 1.207,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-009-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            31.242,
            199.644,
            181.102,
            206.375
          ],
          "line_id": "p0-line-8",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                31.242,
                199.644,
                181.102,
                206.375
              ],
              "baseline_y_mm": 203.263,
              "target_line_id": "p0-line-8",
              "float_above_baseline_mm": 1.207
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 26,
          "ink_area_mm2": 137.871,
          "float_above_baseline_mm": 1.207,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-010-lined_text",
          "page_index": 0,
          "kind": "lined_text",
          "bbox_mm": [
            31.369,
            205.359,
            105.283,
            211.201
          ],
          "line_id": "p0-line-9",
          "cell_id": null,
          "section_id": "p0-sec-1",
          "lines": [
            {
              "bbox_mm": [
                31.369,
                205.359,
                105.283,
                211.201
              ],
              "baseline_y_mm": 208.978,
              "target_line_id": "p0-line-9",
              "float_above_baseline_mm": 1.08
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 13,
          "ink_area_mm2": 72.839,
          "float_above_baseline_mm": 1.08,
          "confidence": 0.95
        },
        {
          "id": "p0-blk-012-table_text",
          "page_index": 0,
          "kind": "table_text",
          "bbox_mm": [
            116.332,
            228.219,
            196.088,
            268.097
          ],
          "line_id": null,
          "cell_id": "p0-table-0-r1c1",
          "section_id": null,
          "lines": [
            {
              "bbox_mm": [
                117.221,
                228.219,
                196.088,
                233.172
              ],
              "baseline_y_mm": 231.203,
              "target_line_id": null,
              "float_above_baseline_mm": 1.627
            },
            {
              "bbox_mm": [
                116.332,
                232.41,
                165.354,
                237.617
              ],
              "baseline_y_mm": 235.649,
              "target_line_id": null,
              "float_above_baseline_mm": -2.819
            },
            {
              "bbox_mm": [
                117.221,
                238.125,
                192.532,
                243.459
              ],
              "baseline_y_mm": 241.49,
              "target_line_id": null,
              "float_above_baseline_mm": 2.745
            },
            {
              "bbox_mm": [
                117.348,
                238.633,
                187.198,
                246.126
              ],
              "baseline_y_mm": 245.681,
              "target_line_id": null,
              "float_above_baseline_mm": -1.446
            },
            {
              "bbox_mm": [
                117.602,
                248.158,
                194.564,
                253.492
              ],
              "baseline_y_mm": 251.65,
              "target_line_id": null,
              "float_above_baseline_mm": -1.713
            },
            {
              "bbox_mm": [
                136.906,
                253.238,
                146.939,
                256.286
              ],
              "baseline_y_mm": 255.968,
              "target_line_id": null,
              "float_above_baseline_mm": -0.329
            },
            {
              "bbox_mm": [
                116.713,
                253.238,
                185.928,
                263.652
              ],
              "baseline_y_mm": 261.556,
              "target_line_id": null,
              "float_above_baseline_mm": -0.214
            },
            {
              "bbox_mm": [
                117.602,
                263.271,
                170.053,
                268.097
              ],
              "baseline_y_mm": 266.002,
              "target_line_id": null,
              "float_above_baseline_mm": 1.042
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 41,
          "ink_area_mm2": 397.935,
          "float_above_baseline_mm": -0.138,
          "confidence": 0.93
        },
        {
          "id": "p0-blk-011-table_text",
          "page_index": 0,
          "kind": "table_text",
          "bbox_mm": [
            33.655,
            228.346,
            84.201,
            263.652
          ],
          "line_id": null,
          "cell_id": "p0-table-0-r1c0",
          "section_id": null,
          "lines": [
            {
              "bbox_mm": [
                34.036,
                228.346,
                84.201,
                233.553
              ],
              "baseline_y_mm": 231.203,
              "target_line_id": null,
              "float_above_baseline_mm": 1.627
            },
            {
              "bbox_mm": [
                33.655,
                238.379,
                79.756,
                243.078
              ],
              "baseline_y_mm": 241.584,
              "target_line_id": null,
              "float_above_baseline_mm": 2.651
            },
            {
              "bbox_mm": [
                34.036,
                248.412,
                78.105,
                253.365
              ],
              "baseline_y_mm": 251.396,
              "target_line_id": null,
              "float_above_baseline_mm": -1.459
            },
            {
              "bbox_mm": [
                34.163,
                258.699,
                82.55,
                263.652
              ],
              "baseline_y_mm": 261.556,
              "target_line_id": null,
              "float_above_baseline_mm": -0.214
            }
          ],
          "text": "",
          "strokes_mm": [],
          "component_count": 23,
          "ink_area_mm2": 147.629,
          "float_above_baseline_mm": 0.651,
          "confidence": 0.93
        },
        {
          "id": "p0-blk-013-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            100.076,
            60.325,
            102.108,
            63.119
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.532,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-014-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            123.952,
            108.585,
            125.476,
            111.633
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 2.161,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-016-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            154.94,
            125.603,
            156.337,
            128.397
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.194,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-017-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            79.248,
            126.873,
            81.661,
            129.667
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 2.419,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-020-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            173.101,
            140.97,
            174.625,
            143.637
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.597,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-021-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            118.872,
            141.986,
            120.523,
            144.653
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.597,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-022-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            161.925,
            152.019,
            163.322,
            154.94
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.5,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-023-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            25.654,
            152.4,
            27.305,
            155.194
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.113,
          "float_above_baseline_mm": null,
          "confidence": 0.96
        },
        {
          "id": "p0-blk-024-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            75.438,
            152.654,
            77.978,
            155.321
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 2.371,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-025-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            26.035,
            159.131,
            27.813,
            161.798
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.806,
          "float_above_baseline_mm": null,
          "confidence": 0.96
        },
        {
          "id": "p0-blk-026-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            76.2,
            159.258,
            78.232,
            162.052
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.742,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-027-short_label",
          "page_index": 0,
          "kind": "short_label",
          "bbox_mm": [
            75.057,
            165.608,
            76.454,
            168.402
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [],
          "component_count": 1,
          "ink_area_mm2": 1.532,
          "float_above_baseline_mm": null,
          "confidence": 0.88
        },
        {
          "id": "p0-blk-015-callout_drawing",
          "page_index": 0,
          "kind": "callout_drawing",
          "bbox_mm": [
            78.486,
            119.253,
            99.187,
            130.429
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [
            [
              [
                78.6765,
                130.2385
              ],
              [
                78.8035,
                130.1115
              ],
              [
                83.1215,
                130.2385
              ],
              [
                83.2485,
                130.1115
              ],
              [
                84.3915,
                130.1115
              ],
              [
                84.6455,
                129.9845
              ],
              [
                86.4235,
                128.4605
              ],
              [
                89.7255,
                126.0475
              ],
              [
                90.7415,
                125.1585
              ],
              [
                91.2495,
                124.9045
              ],
              [
                92.6465,
                123.7615
              ],
              [
                93.5355,
                123.2535
              ],
              [
                94.0435,
                122.7455
              ],
              [
                94.8055,
                122.3645
              ],
              [
                97.3455,
                120.4595
              ],
              [
                98.9965,
                119.4435
              ]
            ]
          ],
          "component_count": 1,
          "ink_area_mm2": 7.742,
          "float_above_baseline_mm": null,
          "confidence": 0.92
        },
        {
          "id": "p0-blk-018-callout_drawing",
          "page_index": 0,
          "kind": "callout_drawing",
          "bbox_mm": [
            118.491,
            137.922,
            135.255,
            145.542
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [
            [
              [
                118.5545,
                145.3515
              ],
              [
                119.3165,
                145.3515
              ],
              [
                119.4435,
                145.2245
              ],
              [
                123.3805,
                145.2245
              ],
              [
                123.5075,
                145.3515
              ],
              [
                124.1425,
                145.3515
              ],
              [
                125.1585,
                144.7165
              ],
              [
                125.6665,
                144.2085
              ],
              [
                126.0475,
                144.0815
              ],
              [
                126.8095,
                143.4465
              ],
              [
                127.3175,
                143.1925
              ],
              [
                128.2065,
                142.4305
              ],
              [
                128.9685,
                142.0495
              ],
              [
                129.3495,
                141.6685
              ],
              [
                133.7945,
                138.7475
              ],
              [
                135.1915,
                137.9855
              ]
            ]
          ],
          "component_count": 1,
          "ink_area_mm2": 5.226,
          "float_above_baseline_mm": null,
          "confidence": 0.92
        },
        {
          "id": "p0-blk-019-callout_drawing",
          "page_index": 0,
          "kind": "callout_drawing",
          "bbox_mm": [
            158.242,
            139.573,
            177.673,
            144.653
          ],
          "line_id": null,
          "cell_id": null,
          "section_id": null,
          "lines": [],
          "text": "",
          "strokes_mm": [
            [
              [
                177.6095,
                144.3355
              ],
              [
                177.2285,
                144.2085
              ],
              [
                177.1015,
                144.3355
              ],
              [
                176.0855,
                144.3355
              ],
              [
                175.9585,
                144.4625
              ],
              [
                173.0375,
                144.4625
              ],
              [
                172.9105,
                144.3355
              ],
              [
                171.1325,
                144.2085
              ],
              [
                169.9895,
                143.7005
              ],
              [
                169.6085,
                143.7005
              ],
              [
                169.2275,
                143.4465
              ],
              [
                168.8465,
                143.4465
              ],
              [
                168.0845,
                143.0655
              ],
              [
                167.7035,
                143.0655
              ],
              [
                167.3225,
                142.8115
              ],
              [
                165.9255,
                142.4305
              ],
              [
                165.5445,
                142.1765
              ],
              [
                165.1635,
                142.1765
              ],
              [
                164.7825,
                141.9225
              ],
              [
                164.4015,
                141.9225
              ],
              [
                163.7665,
                141.5415
              ],
              [
                163.3855,
                141.5415
              ],
              [
                163.0045,
                141.2875
              ],
              [
                161.2265,
                140.7795
              ],
              [
                160.5915,
                140.3985
              ],
              [
                159.5755,
                140.1445
              ],
              [
                158.4325,
                139.6365
              ]
            ]
          ],
          "component_count": 1,
          "ink_area_mm2": 6.532,
          "float_above_baseline_mm": null,
          "confidence": 0.92
        }
      ],
      "dominant_line_step_mm": 5.6868,
      "registration": {
        "applied": false,
        "method": "identity",
        "dx_mm": 0.0,
        "dy_mm": 0.0,
        "scale_x": 1.0,
        "scale_y": 1.0,
        "rotation_deg": 0.0,
        "phase_response": 0.7317,
        "inlier_ratio": 0.0,
        "correlation_before": 0.7815,
        "correlation_after": 0.7815,
        "matrix_filled_to_blank": [
          [
            1.0,
            0.0,
            0.0
          ],
          [
            0.0,
            1.0,
            0.0
          ],
          [
            0.0,
            0.0,
            1.0
          ]
        ],
        "elapsed_ms": 63.78
      },
      "segmentation": {
        "mode": "subtract_blank",
        "ink_rgb": [
          76,
          98,
          175
        ],
        "chromatic_ink": true,
        "ink_pixels": 110896,
        "ink_area_mm2": 1788.642,
        "component_count": 399,
        "excluded_regions": 0
      },
      "artifacts": {
        "aligned": "/api/analysis/f4d4b23e2e7e/artifact/aligned/0.png",
        "mask": "/api/analysis/f4d4b23e2e7e/artifact/mask/0.png",
        "overlay": "/api/analysis/f4d4b23e2e7e/artifact/overlay/0.png"
      }
    }
  ],
  "summary": {
    "page_count": 1,
    "writing_lines": 11,
    "tables": 1,
    "table_cells": 4,
    "dominant_line_step_mm": 5.6868,
    "total_blocks": 27,
    "lined_text": 10,
    "table_text": 2,
    "short_label": 12,
    "callout_drawing": 3,
    "vectorized_polylines": 3,
    "mean_float_above_baseline_mm": 1.137
  }
};
