"""Source-field contracts that are safe to define before extraction."""

CAMIS_COLUMN = "camis"
CAMIS_PANDAS_DTYPE = "string"
CAMIS_DUCKDB_TYPE = "VARCHAR"

SOURCE_CSV_COLUMNS = (
    "CAMIS",
    "DBA",
    "BORO",
    "BUILDING",
    "STREET",
    "ZIPCODE",
    "PHONE",
    "CUISINE DESCRIPTION",
    "INSPECTION DATE",
    "ACTION",
    "VIOLATION CODE",
    "VIOLATION DESCRIPTION",
    "CRITICAL FLAG",
    "SCORE",
    "GRADE",
    "GRADE DATE",
    "RECORD DATE",
    "INSPECTION TYPE",
    "Latitude",
    "Longitude",
    "Community Board",
    "Council District",
    "Census Tract",
    "BIN",
    "BBL",
    "NTA",
    "Location",
)
