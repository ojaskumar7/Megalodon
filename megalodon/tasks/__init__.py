from . import aggregation, filtering, profiling

TASKS = {
    "aggregate": (aggregation.aggregate, aggregation.finish),
    "filter": (filtering.filter_rows, filtering.finish),
    "profile": (profiling.profile, profiling.finish),
}


def validate(spec, columns):
    task = spec.get("task")
    if task == "aggregate":
        for key in ("group", "value"):
            if spec.get(key) not in columns:
                raise ValueError(f"Choose a valid {key} column")
    elif task == "filter":
        filtering.conditions(spec, columns)
    elif task == "profile":
        marked = spec.get("numeric_columns")
        if not isinstance(marked, list) or any(col not in columns for col in marked):
            raise ValueError("Select numeric columns from the dataset header")
    else:
        raise ValueError("Unknown task")
