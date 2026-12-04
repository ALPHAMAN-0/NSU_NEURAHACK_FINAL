# Live API Payloads for UI Redesign

## GET /health
`json
{
  "status": "ok",
  "db_writable": true,
  "ingest_last_run": "2025-12-01T16:14:00Z",
  "roles": {
    "temporal": "up",
    "hydraulic": "up",
    "reports": "up",
    "impact": "up"
  },
  "fusion": "up",
  "as_of": "2025-12-01T16:14:00Z",
  "scenario": "baseline",
  "applied_scenarios": [],
  "policy_version": "fusion-1.0",
  "degraded_dma_count": 0,
  "faults": {}
}
`

## GET /queue?limit=3 (top 3 items)
`json
{
  "as_of": "2025-12-01T16:14:00Z",
  "scenario": "baseline",
  "applied_scenarios": [],
  "policy_version": "fusion-1.0",
  "slots_free": 1,
  "stale_snapshot": false,
  "snapshot_age_s": 0.0,
  "degraded_reason": null,
  "faults": {},
  "items": [
    {
      "dma_id": "DMA-MDP-007",
      "name": "Mirpur-10 Block A",
      "zone_code": "MDP",
      "has_geometry": true,
      "centroid_lat": 23.8066,
      "centroid_lon": 90.3683,
      "rank": 1,
      "priority_score": 0.6482,
      "pattern": "suspected physical loss + heat demand surge",
      "confidence": 0.829,
      "review_required": false,
      "freshness": {
        "feed_status": "live",
        "last_live_at": "2025-11-30T18:00:00Z",
        "obs_ts": "2025-12-01T00:00:00Z",
        "flag_ts": "2025-11-30T18:00:00Z",
        "feed_age_minutes": 0.0,
        "obs_age_minutes": 974.0,
        "stale": false
      },
      "factors": [
        {
          "key": "temporal",
          "label": "Temporal",
          "value": 1.0,
          "weight": 0.38,
          "contribution": 0.38
        },
        {
          "key": "hydraulic",
          "label": "Hydraulic",
          "value": 0.714,
          "weight": 0.17,
          "contribution": 0.1214
        },
        {
          "key": "reports",
          "label": "Reports",
          "value": 0.0,
          "weight": 0.22,
          "contribution": 0.0
        },
        {
          "key": "impact",
          "label": "Impact",
          "value": 0.638,
          "weight": 0.23,
          "contribution": 0.1468
        }
      ],
      "evidence": [
        {
          "kind": "temporal_baseline",
          "text": "Night flow 23.4 kL/h (+56.3% vs 27d baseline median 15.0, MAD=0.30, z=8.00, CUSUM=15.02); apparent loss 160.0 kL/d (baseline 10.1, z=8.00).",
          "refs": [
            {
              "table": "observations",
              "id": "12",
              "field": "night_flow_kl_h"
            }
          ]
        },
        {
          "kind": "multi_cause_demand_surge",
          "text": "Co-occurring heat/demand surge detected on 2025-11-29 (metered & inflow rose together >=4% with flat night flow) alongside physical-loss uplift on 2025-11-30, 2025-12-01.",
          "refs": [
            {
              "table": "observations",
              "id": "12",
              "field": "inflow_kl"
            }
          ]
        },
        {
          "kind": "pressure_event",
          "text": "Sensor SNS-MDP-07B (high) at 128 kPa (consistent with night-flow uplift).",
          "refs": [
            {
              "table": "pressure_events",
              "id": "PE-4402",
              "field": "pressure_kpa"
            }
          ]
        },
        {
          "kind": "work_order_age",
          "text": "WO-9012 (assigned) open 6.3d, SLA 72h left.",
          "refs": [
            {
              "table": "work_orders",
              "id": "WO-9012",
              "field": "opened_at"
            }
          ]
        },
        {
          "kind": "impact_factors",
          "text": "Pop=55,000, pipe=22.0 km, critical sites=(school:Mirpur-10 High School), est loss=160.0 kL/d.",
          "refs": [
            {
              "table": "dmas",
              "id": "DMA-MDP-007",
              "field": "population_est"
            }
          ]
        }
      ],
      "gaps": [],
      "alternatives": [
        "compare night-flow residual after heat peak"
      ],
      "next_step": "Acoustic survey — verify physical loss component alongside seasonal demand surge",
      "alert_bn": "DMA-MDP-007: সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। রাতের প্রবাহ 23.4 কি.লি./ঘণ্টা, স্বাভাবিক 15.0 (প্রায় 1.6 গুণ)। চাপ ফিড: সচল। নিশ্চিত নয় — যাচাই ছাড়া খনন করবেন না।",
      "capacity": {
        "slots_free": 1,
        "available_crews": [
          "CREW-N1"
        ],
        "assigned_crew_id": null,
        "blocked": false
      },
      "report_summary": {
        "raw": 0,
        "explicit_dups": 0,
        "unique": 0,
        "ambiguous": 0
      },
      "case": null,
      "rank_frozen": false,
      "as_of": "2025-12-01T16:14:00Z",
      "policy_version": "fusion-1.0"
    },
    {
      "dma_id": "DMA-GUL-014",
      "name": "Mohammadpur Beribadh",
      "zone_code": "GUL",
      "has_geometry": true,
      "centroid_lat": 23.7563,
      "centroid_lon": 90.3689,
      "rank": 2,
      "priority_score": 0.6307,
      "pattern": "suspected physical loss",
      "confidence": 0.851,
      "review_required": false,
      "freshness": {
        "feed_status": "live",
        "last_live_at": "2025-12-01T14:00:00Z",
        "obs_ts": "2025-12-01T00:00:00Z",
        "flag_ts": "2025-12-01T14:00:00Z",
        "feed_age_minutes": 0.0,
        "obs_age_minutes": 974.0,
        "stale": false
      },
      "factors": [
        {
          "key": "temporal",
          "label": "Temporal",
          "value": 0.859,
          "weight": 0.38,
          "contribution": 0.3264
        },
        {
          "key": "hydraulic",
          "label": "Hydraulic",
          "value": 0.626,
          "weight": 0.17,
          "contribution": 0.1065
        },
        {
          "key": "reports",
          "label": "Reports",
          "value": 0.19,
          "weight": 0.22,
          "contribution": 0.0418
        },
        {
          "key": "impact",
          "label": "Impact",
          "value": 0.678,
          "weight": 0.23,
          "contribution": 0.156
        }
      ],
      "evidence": [
        {
          "kind": "temporal_baseline",
          "text": "Night flow 21.5 kL/h (+17.7% vs 27d baseline median 18.3, MAD=0.42, z=5.20, CUSUM=7.53); apparent loss 72.0 kL/d (baseline 34.2, z=6.37).",
          "refs": [
            {
              "table": "observations",
              "id": "4",
              "field": "night_flow_kl_h"
            }
          ]
        },
        {
          "kind": "pressure_event",
          "text": "Sensor SNS-GUL-14A (medium) at 142 kPa (consistent with night-flow uplift).",
          "refs": [
            {
              "table": "pressure_events",
              "id": "PE-4401",
              "field": "pressure_kpa"
            }
          ]
        },
        {
          "kind": "work_order_age",
          "text": "WO-8831 (open) open 13.3d, SLA 36h left.",
          "refs": [
            {
              "table": "work_orders",
              "id": "WO-8831",
              "field": "opened_at"
            }
          ]
        },
        {
          "kind": "report_cluster",
          "text": "3 reports in 24h (1 explicit dups, 0 semantic-ambiguous excluded) collapsed to 1 unique cluster(s); burst_z=0.50. Top terms: ব, র, ম, প.",
          "refs": [
            {
              "table": "reports",
              "id": "RPT-1001",
              "field": "cluster_id"
            }
          ]
        },
        {
          "kind": "impact_factors",
          "text": "Pop=42,000, pipe=18.2 km, critical sites=(clinic:Mohammadpur Community Clinic, school:Beribadh Govt Primary School), est loss=72.0 kL/d.",
          "refs": [
            {
              "table": "dmas",
              "id": "DMA-GUL-014",
              "field": "population_est"
            }
          ]
        }
      ],
      "gaps": [],
      "alternatives": [
        "step-test isolation if acoustic inconclusive"
      ],
      "next_step": "Acoustic crew — verify suspected loss before excavation",
      "alert_bn": "DMA-GUL-014: সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। রাতের প্রবাহ 21.5 কি.লি./ঘণ্টা, স্বাভাবিক 18.3 (প্রায় 1.2 গুণ)। চাপ ফিড: সচল। নিশ্চিত নয় — যাচাই ছাড়া খনন করবেন না।",
      "capacity": {
        "slots_free": 1,
        "available_crews": [
          "CREW-N1"
        ],
        "assigned_crew_id": "CREW-N1",
        "blocked": false
      },
      "report_summary": {
        "raw": 3,
        "explicit_dups": 1,
        "unique": 1,
        "ambiguous": 0
      },
      "case": {
        "case_id": "CASE-WO-8831",
        "wo_id": "WO-8831",
        "status": "assigned",
        "owner_role": "crew_lead_night",
        "assigned_crew_id": "CREW-N1",
        "next_step": "Acoustic crew — verify before excavation"
      },
      "rank_frozen": false,
      "as_of": "2025-12-01T16:14:00Z",
      "policy_version": "fusion-1.0"
    },
    {
      "dma_id": "DMA-JTR-002",
      "name": "Jatrabari Kadamtali",
      "zone_code": "JTR",
      "has_geometry": false,
      "centroid_lat": 23.7102,
      "centroid_lon": 90.4431,
      "rank": 3,
      "priority_score": 0.118,
      "pattern": "baseline monitoring (low suspected risk)",
      "confidence": 0.714,
      "review_required": true,
      "freshness": {
        "feed_status": "live",
        "last_live_at": "2025-12-01T00:00:00Z",
        "obs_ts": "2025-12-01T00:00:00Z",
        "flag_ts": null,
        "feed_age_minutes": 974.0,
        "obs_age_minutes": 974.0,
        "stale": false
      },
      "factors": [
        {
          "key": "temporal",
          "label": "Temporal",
          "value": 0.0,
          "weight": 0.38,
          "contribution": 0.0001
        },
        {
          "key": "hydraulic",
          "label": "Hydraulic",
          "value": 0.0,
          "weight": 0.17,
          "contribution": 0.0
        },
        {
          "key": "reports",
          "label": "Reports",
          "value": 0.0,
          "weight": 0.22,
          "contribution": 0.0
        },
        {
          "key": "impact",
          "label": "Impact",
          "value": 0.512,
          "weight": 0.23,
          "contribution": 0.1179
        }
      ],
      "evidence": [
        {
          "kind": "temporal_baseline",
          "text": "Night flow 14.1 kL/h (+0.0% vs 27d baseline median 14.1, MAD=0.36, z=0.00, CUSUM=0.00); apparent loss 15.0 kL/d (baseline 15.0, z=0.01).",
          "refs": [
            {
              "table": "observations",
              "id": "13",
              "field": "night_flow_kl_h"
            }
          ]
        },
        {
          "kind": "impact_factors",
          "text": "Pop=47,000, pipe=19.6 km, critical sites=(hospital:Jatrabari General Hospital), est loss=15.0 kL/d.",
          "refs": [
            {
              "table": "dmas",
              "id": "DMA-JTR-002",
              "field": "population_est"
            }
          ]
        }
      ],
      "gaps": [
        "hydraulic"
      ],
      "alternatives": [
        "queued — no crew capacity this shift"
      ],
      "next_step": "Routine monitoring — verify only if new signals arrive",
      "alert_bn": "DMA-JTR-002: সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। রাতের প্রবাহ 14.1 কি.লি./ঘণ্টা, স্বাভাবিক 14.1 (প্রায় 1.0 গুণ)। চাপ ফিড: সচল। নিশ্চিত নয় — যাচাই ছাড়া খনন করবেন না।",
      "capacity": {
        "slots_free": 1,
        "available_crews": [
          "CREW-N1"
        ],
        "assigned_crew_id": null,
        "blocked": true
      },
      "report_summary": {
        "raw": 0,
        "explicit_dups": 0,
        "unique": 0,
        "ambiguous": 0
      },
      "case": null,
      "rank_frozen": false,
      "as_of": "2025-12-01T16:14:00Z",
      "policy_version": "fusion-1.0"
    }
  ]
}
`

## GET /dma/DMA-GUL-014
`json
{
  "dma": {
    "dma_id": "DMA-GUL-014",
    "name": "Mohammadpur Beribadh",
    "zone_code": "GUL",
    "centroid_lat": 23.7563,
    "centroid_lon": 90.3689,
    "population_est": 42000,
    "pipe_km_est": 18.2,
    "parent_dma_id": null,
    "has_geometry": 1
  },
  "decision": {
    "dma_id": "DMA-GUL-014",
    "name": "Mohammadpur Beribadh",
    "zone_code": "GUL",
    "has_geometry": true,
    "centroid_lat": 23.7563,
    "centroid_lon": 90.3689,
    "rank": 2,
    "priority_score": 0.6307,
    "pattern": "suspected physical loss",
    "confidence": 0.851,
    "review_required": false,
    "freshness": {
      "feed_status": "live",
      "last_live_at": "2025-12-01T14:00:00Z",
      "obs_ts": "2025-12-01T00:00:00Z",
      "flag_ts": "2025-12-01T14:00:00Z",
      "feed_age_minutes": 0.0,
      "obs_age_minutes": 974.0,
      "stale": false
    },
    "factors": [
      {
        "key": "temporal",
        "label": "Temporal",
        "value": 0.859,
        "weight": 0.38,
        "contribution": 0.3264
      },
      {
        "key": "hydraulic",
        "label": "Hydraulic",
        "value": 0.626,
        "weight": 0.17,
        "contribution": 0.1065
      },
      {
        "key": "reports",
        "label": "Reports",
        "value": 0.19,
        "weight": 0.22,
        "contribution": 0.0418
      },
      {
        "key": "impact",
        "label": "Impact",
        "value": 0.678,
        "weight": 0.23,
        "contribution": 0.156
      }
    ],
    "evidence": [
      {
        "kind": "temporal_baseline",
        "text": "Night flow 21.5 kL/h (+17.7% vs 27d baseline median 18.3, MAD=0.42, z=5.20, CUSUM=7.53); apparent loss 72.0 kL/d (baseline 34.2, z=6.37).",
        "refs": [
          {
            "table": "observations",
            "id": "4",
            "field": "night_flow_kl_h"
          }
        ]
      },
      {
        "kind": "pressure_event",
        "text": "Sensor SNS-GUL-14A (medium) at 142 kPa (consistent with night-flow uplift).",
        "refs": [
          {
            "table": "pressure_events",
            "id": "PE-4401",
            "field": "pressure_kpa"
          }
        ]
      },
      {
        "kind": "work_order_age",
        "text": "WO-8831 (open) open 13.3d, SLA 36h left.",
        "refs": [
          {
            "table": "work_orders",
            "id": "WO-8831",
            "field": "opened_at"
          }
        ]
      },
      {
        "kind": "report_cluster",
        "text": "3 reports in 24h (1 explicit dups, 0 semantic-ambiguous excluded) collapsed to 1 unique cluster(s); burst_z=0.50. Top terms: ব, র, ম, প.",
        "refs": [
          {
            "table": "reports",
            "id": "RPT-1001",
            "field": "cluster_id"
          }
        ]
      },
      {
        "kind": "impact_factors",
        "text": "Pop=42,000, pipe=18.2 km, critical sites=(clinic:Mohammadpur Community Clinic, school:Beribadh Govt Primary School), est loss=72.0 kL/d.",
        "refs": [
          {
            "table": "dmas",
            "id": "DMA-GUL-014",
            "field": "population_est"
          }
        ]
      }
    ],
    "gaps": [],
    "alternatives": [
      "step-test isolation if acoustic inconclusive"
    ],
    "next_step": "Acoustic crew — verify suspected loss before excavation",
    "alert_bn": "DMA-GUL-014: সন্দেহজনক পানি অপচয় — যাচাই প্রয়োজন। রাতের প্রবাহ 21.5 কি.লি./ঘণ্টা, স্বাভাবিক 18.3 (প্রায় 1.2 গুণ)। চাপ ফিড: সচল। নিশ্চিত নয় — যাচাই ছাড়া খনন করবেন না।",
    "capacity": {
      "slots_free": 1,
      "available_crews": [
        "CREW-N1"
      ],
      "assigned_crew_id": "CREW-N1",
      "blocked": false
    },
    "report_summary": {
      "raw": 3,
      "explicit_dups": 1,
      "unique": 1,
      "ambiguous": 0
    },
    "case": {
      "case_id": "CASE-WO-8831",
      "wo_id": "WO-8831",
      "status": "assigned",
      "owner_role": "crew_lead_night",
      "assigned_crew_id": "CREW-N1",
      "next_step": "Acoustic crew — verify before excavation"
    },
    "rank_frozen": false,
    "as_of": "2025-12-01T16:14:00Z",
    "policy_version": "fusion-1.0"
  },
  "observations": [
    {
      "obs_id": 4,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-12-01T00:00:00Z",
      "inflow_kl": 778.0,
      "metered_consumption_kl": 706.0,
      "night_flow_kl_h": 21.5,
      "flags_json": "[\"ok\"]",
      "source": "starter",
      "is_synthetic": 0
    },
    {
      "obs_id": 3,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-30T00:00:00Z",
      "inflow_kl": 759.0,
      "metered_consumption_kl": 704.0,
      "night_flow_kl_h": 19.8,
      "flags_json": "[\"ok\"]",
      "source": "starter",
      "is_synthetic": 0
    },
    {
      "obs_id": 2,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-29T00:00:00Z",
      "inflow_kl": 747.0,
      "metered_consumption_kl": 705.0,
      "night_flow_kl_h": 19.1,
      "flags_json": "[\"ok\"]",
      "source": "starter",
      "is_synthetic": 0
    },
    {
      "obs_id": 1,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-28T00:00:00Z",
      "inflow_kl": 735.0,
      "metered_consumption_kl": 700.0,
      "night_flow_kl_h": 18.2,
      "flags_json": "[\"ok\"]",
      "source": "starter",
      "is_synthetic": 0
    },
    {
      "obs_id": 98,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-27T00:00:00Z",
      "inflow_kl": 745.96,
      "metered_consumption_kl": 710.05,
      "night_flow_kl_h": 17.66,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 97,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-26T00:00:00Z",
      "inflow_kl": 721.05,
      "metered_consumption_kl": 687.69,
      "night_flow_kl_h": 18.08,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 96,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-25T00:00:00Z",
      "inflow_kl": 694.3,
      "metered_consumption_kl": 657.8,
      "night_flow_kl_h": 18.26,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 95,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-24T00:00:00Z",
      "inflow_kl": 728.56,
      "metered_consumption_kl": 695.25,
      "night_flow_kl_h": 18.4,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 94,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-23T00:00:00Z",
      "inflow_kl": 796.94,
      "metered_consumption_kl": 766.03,
      "night_flow_kl_h": 19.27,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 93,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-22T00:00:00Z",
      "inflow_kl": 777.09,
      "metered_consumption_kl": 743.8,
      "night_flow_kl_h": 18.43,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 92,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-21T00:00:00Z",
      "inflow_kl": 689.52,
      "metered_consumption_kl": 656.13,
      "night_flow_kl_h": 18.72,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    },
    {
      "obs_id": 91,
      "dma_id": "DMA-GUL-014",
      "ts": "2025-11-20T00:00:00Z",
      "inflow_kl": 694.97,
      "metered_consumption_kl": 658.71,
      "night_flow_kl_h": 18.2,
      "flags_json": "[\"ok\"]",
      "source": "extended_baseline",
      "is_synthetic": 1
    }
  ],
  "dma_flags": [],
  "pressure_status": {
    "dma_id": "DMA-GUL-014",
    "sensor_id": "SNS-GUL-14A",
    "feed_status": "live",
    "last_live_at": "2025-12-01T14:00:00Z",
    "applied_at": "2025-12-01T14:00:00Z",
    "global_ingest_status": "ok"
  },
  "pressure_events": [
    {
      "event_id": "PE-4401",
      "dma_id": "DMA-GUL-014",
      "ts_start": "2025-12-01T14:00:00Z",
      "ts_end": null,
      "severity": "medium",
      "pressure_kpa": 142.0,
      "sensor_id": "SNS-GUL-14A",
      "feed_status": "live"
    }
  ],
  "critical_sites": [
    {
      "site_id": "SITE-001",
      "name": "Mohammadpur Community Clinic",
      "site_type": "clinic",
      "dma_id": "DMA-GUL-014",
      "lat": 23.7551,
      "lon": 90.3695
    },
    {
      "site_id": "SITE-002",
      "name": "Beribadh Govt Primary School",
      "site_type": "school",
      "dma_id": "DMA-GUL-014",
      "lat": 23.7578,
      "lon": 90.3672
    }
  ],
  "work_orders": [
    {
      "wo_id": "WO-8831",
      "dma_id": "DMA-GUL-014",
      "opened_at": "2025-11-18T08:00:00Z",
      "type": "suspected_leak",
      "status": "open",
      "priority_hint": "high",
      "sla_hours_remaining": 36.0,
      "assignee_role": "crew_lead_night",
      "assigned_crew_id": "CREW-N1",
      "closed_at": null,
      "resolution_code": null,
      "notes": null,
      "type_label": "Suspected leak (field verification)"
    }
  ],
  "reports": [
    {
      "report_id": "RPT-1003",
      "ts": "2025-12-01T16:14:00Z",
      "channel": "social",
      "dma_id": "DMA-GUL-014",
      "landmark": "Beribadh",
      "lang_label": "mixed",
      "lang_detected": "bn",
      "text": "বেড়িবাধে পানি আসে না পুরো রাত",
      "duplicate_of": "RPT-1001",
      "cluster_id": null,
      "semantic_ambiguous": 0,
      "ambiguity_flag": 0,
      "review_required": 0
    },
    {
      "report_id": "RPT-1002",
      "ts": "2025-12-01T16:12:00Z",
      "channel": "app",
      "dma_id": "DMA-GUL-014",
      "landmark": "Beribadh",
      "lang_label": "en",
      "lang_detected": "en",
      "text": "Low pressure near Beribadh WASA line",
      "duplicate_of": null,
      "cluster_id": "CL-DMA-GUL-014-1",
      "semantic_ambiguous": 0,
      "ambiguity_flag": 0,
      "review_required": 0
    },
    {
      "report_id": "RPT-1001",
      "ts": "2025-12-01T16:05:00Z",
      "channel": "social",
      "dma_id": "DMA-GUL-014",
      "landmark": "Beribadh",
      "lang_label": "bn",
      "lang_detected": "bn",
      "text": "মোহাম্মদপুর বেড়িবাধে পানির চাপ খুব কম",
      "duplicate_of": null,
      "cluster_id": "CL-DMA-GUL-014-1",
      "semantic_ambiguous": 0,
      "ambiguity_flag": 0,
      "review_required": 0
    }
  ],
  "role_outputs": [
    {
      "role": "impact",
      "available": 1,
      "score": 0.6781,
      "confidence": 0.9,
      "pattern": null,
      "evidence_json": "[{\"kind\": \"impact_factors\", \"text\": \"Pop=42,000, pipe=18.2 km, critical sites=(clinic:Mohammadpur Community Clinic, school:Beribadh Govt Primary School), est loss=72.0 kL/d.\", \"refs\": [{\"table\": \"dmas\", \"id\": \"DMA-GUL-014\", \"field\": \"population_est\"}]}]",
      "meta_json": "{\"f_pop\": 0.7, \"f_pipe\": 0.728, \"f_sites\": 0.867, \"f_loss\": 0.6, \"f_sla\": 0.75, \"f_rep\": 0.2, \"critical_site_count\": 2}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "role": "reports",
      "available": 1,
      "score": 0.19,
      "confidence": 0.8,
      "pattern": null,
      "evidence_json": "[{\"kind\": \"report_cluster\", \"text\": \"3 reports in 24h (1 explicit dups, 0 semantic-ambiguous excluded) collapsed to 1 unique cluster(s); burst_z=0.50. Top terms: ব, র, ম, প.\", \"refs\": [{\"table\": \"reports\", \"id\": \"RPT-1001\", \"field\": \"cluster_id\"}]}]",
      "meta_json": "{\"raw\": 3, \"explicit_dups\": 1, \"unique\": 1, \"ambiguous\": 0, \"burst_z\": 0.5}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "role": "hydraulic",
      "available": 1,
      "score": 0.6263,
      "confidence": 0.85,
      "pattern": "hydraulic_stress",
      "evidence_json": "[{\"kind\": \"pressure_event\", \"text\": \"Sensor SNS-GUL-14A (medium) at 142 kPa (consistent with night-flow uplift).\", \"refs\": [{\"table\": \"pressure_events\", \"id\": \"PE-4401\", \"field\": \"pressure_kpa\"}]}, {\"kind\": \"work_order_age\", \"text\": \"WO-8831 (open) open 13.3d, SLA 36h left.\", \"refs\": [{\"table\": \"work_orders\", \"id\": \"WO-8831\", \"field\": \"opened_at\"}]}]",
      "meta_json": "{\"feed_status\": \"live\", \"open_wo_count\": 1}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "role": "temporal",
      "available": 1,
      "score": 0.859,
      "confidence": 0.85,
      "pattern": "physical_loss",
      "evidence_json": "[{\"kind\": \"temporal_baseline\", \"text\": \"Night flow 21.5 kL/h (+17.7% vs 27d baseline median 18.3, MAD=0.42, z=5.20, CUSUM=7.53); apparent loss 72.0 kL/d (baseline 34.2, z=6.37).\", \"refs\": [{\"table\": \"observations\", \"id\": \"4\", \"field\": \"night_flow_kl_h\"}]}]",
      "meta_json": "{\"z_nf\": 5.203, \"z_loss\": 6.367, \"max_recent_z_nf\": 5.203, \"cusum\": 7.525, \"pct_uplift\": 17.74, \"apparent_loss_kl\": 72.0, \"baseline_nf_median\": 18.26, \"baseline_nf_mad\": 0.42, \"surge_days\": [], \"leak_days\": [\"2025-11-30\", \"2025-12-01\"], \"latest_obs_ts\": \"2025-12-01T00:00:00Z\"}",
      "ts": "2025-12-01T16:14:00Z"
    }
  ]
}
`

## GET /ingest/rejections
`json
{
  "count": 6,
  "items": [
    {
      "id": 1,
      "source_file": "invalid_ingest.csv",
      "row_no": 1,
      "reason": "-50.0 is less than the minimum of 0\n\nFailed validating 'minimum' in schema['properties']['metered_consumption_kl']:\n    {'type': 'number', 'minimum': 0}\n\nOn instance['metered_consumption_kl']:\n    -50.0",
      "raw_json": "{\"dma_id\": \"DMA-GUL-014\", \"ts\": \"2025-12-02T00:00:00Z\", \"metered_consumption_kl\": \"-50.0\", \"night_flow_kl_h\": \"18.9\", \"inflow_kl\": \"745.0\", \"data_quality_flags\": \"ok\", \"ground_truth_tag\": \"\"}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "id": 2,
      "source_file": "invalid_ingest.csv",
      "row_no": 2,
      "reason": "invalid ISO date-time: 'not-a-timestamp'",
      "raw_json": "{\"dma_id\": \"DMA-GUL-014\", \"ts\": \"not-a-timestamp\", \"metered_consumption_kl\": \"707.0\", \"night_flow_kl_h\": \"18.9\", \"inflow_kl\": \"745.0\", \"data_quality_flags\": \"ok\", \"ground_truth_tag\": \"\"}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "id": 3,
      "source_file": "invalid_ingest.csv",
      "row_no": 3,
      "reason": "unknown or empty dma_id: 'DMA-XXX-999'",
      "raw_json": "{\"dma_id\": \"DMA-XXX-999\", \"ts\": \"2025-12-02T00:00:00Z\", \"metered_consumption_kl\": \"707.0\", \"night_flow_kl_h\": \"18.9\", \"inflow_kl\": \"745.0\", \"data_quality_flags\": \"ok\", \"ground_truth_tag\": \"\"}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "id": 4,
      "source_file": "invalid_ingest.csv",
      "row_no": 4,
      "reason": "invalid data_quality_flags: ['unknown_flag']",
      "raw_json": "{\"dma_id\": \"DMA-DHN-003\", \"ts\": \"2025-12-02T00:00:00Z\", \"metered_consumption_kl\": \"382.5\", \"night_flow_kl_h\": \"12.4\", \"inflow_kl\": \"392.0\", \"data_quality_flags\": \"unknown_flag\", \"ground_truth_tag\": \"\"}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "id": 5,
      "source_file": "invalid_ingest.csv",
      "row_no": 5,
      "reason": "could not convert string to float: 'abc'",
      "raw_json": "{\"dma_id\": \"DMA-MDP-007\", \"ts\": \"2025-12-02T00:00:00Z\", \"metered_consumption_kl\": \"abc\", \"night_flow_kl_h\": \"23.4\", \"inflow_kl\": \"715.0\", \"data_quality_flags\": \"ok\", \"ground_truth_tag\": \"\"}",
      "ts": "2025-12-01T16:14:00Z"
    },
    {
      "id": 6,
      "source_file": "invalid_ingest.csv",
      "row_no": 6,
      "reason": "unknown or empty dma_id: ''",
      "raw_json": "{\"dma_id\": \"\", \"ts\": \"2025-12-02T00:00:00Z\", \"metered_consumption_kl\": \"400.0\", \"night_flow_kl_h\": \"15.0\", \"inflow_kl\": \"410.0\", \"data_quality_flags\": \"ok\", \"ground_truth_tag\": \"\"}",
      "ts": "2025-12-01T16:14:00Z"
    }
  ]
}
`
