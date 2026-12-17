"""Specialization tracks for 100 Days of Data.

Each track lines up with skills that data science / data analyst internship
postings ask for. Every day's meta.json lists its tracks (ids below), and
publish.rebuild_index() turns them into the README "Specializations" table and
the gallery filters.
"""

TRACKS = {
    "ml": {
        "name": "Machine learning & neural networks",
        "asks": "scikit-learn, Keras, TensorFlow or PyTorch; classification, regression, clustering; model evaluation",
        "seen_in": "Leidos Data Science, Grainger Data Science, Visa Data & AI, Trane AI & Analytics",
    },
    "stats": {
        "name": "Statistics & experimentation",
        "asks": "statistical modeling, regression, distributions, A/B testing and experimentation",
        "seen_in": "Grainger Data Science, Grainger BI (A/B testing), Booz Allen, Merck Biostatistics",
    },
    "forecast": {
        "name": "Time series & forecasting",
        "asks": "time-series modeling, trends over time, forecasting",
        "seen_in": "Constellation Load Forecasting, Grainger Data Science",
    },
    "bi": {
        "name": "Dashboards & BI",
        "asks": "Tableau / Power BI style dashboards, KPIs, filters and drill-downs, Excel pivots",
        "seen_in": "Regeneron Dashboards, Grainger BI, Live Nation Venue Analytics, LPL Financial, Volvo BI",
    },
    "sql": {
        "name": "SQL & data wrangling",
        "asks": "SQL (Snowflake, Teradata), joins, aggregation, cleaning and combining sources",
        "seen_in": "Grainger BI, Grainger Data Science, Trane AI & Analytics, Live Nation Venue Analytics",
    },
    "geo": {
        "name": "Geospatial & mapping",
        "asks": "maps, choropleths, location data, GIS-style joins",
        "seen_in": "MTA, NYC agencies, Empire Center policy data, Booz Allen",
    },
    "nlp": {
        "name": "NLP & text mining",
        "asks": "text mining, entity extraction, summarization, LLM tools",
        "seen_in": "Leidos Data Science, Grainger Data Science, Live Nation (LLM use)",
    },
    "js": {
        "name": "Interactive JavaScript (D3)",
        "asks": "D3.js and web-based interactive visualization",
        "seen_in": "Leidos (Tableau or D3.js preferred), data-viz and newsroom roles",
    },
    "public": {
        "name": "Public sector & policy data",
        "asks": "government and civic data, policy research",
        "seen_in": "MTA Emerging Talent, NYC/NYS agencies, Empire Center Policy Data Analyst",
    },
    "sports": {
        "name": "Sports & entertainment analytics",
        "asks": "sports and live-event data, performance and fan analytics",
        "seen_in": "Live Nation Venue Analytics, FOX News Media Data Analytics",
    },
}
