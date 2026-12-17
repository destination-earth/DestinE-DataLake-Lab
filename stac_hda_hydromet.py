"""Prepare HydroMet output for integration into the DestinE Data Lake (HDA).

The script walks an input directory (default: ``appdata``), reads the
metadata of every HydroMet NetCDF and csv file it finds, arranges the files
into the HDA item folder structure and writes the STAC collection metadata.

Metadata is taken from the files themselves instead of being hardcoded:

* csv files: the ``# Key: Value`` header, e.g.::

    #  Date: 2026-09-01 06:21:01.947176
    #  Description: Detected extreme rain events from 2015_01_03_T05_00 to 2049_12_30_T01_00
    #  HydroMet: 1.2.0
    #  Model/Source: IFS-NEMO
    #  Experiment: ssp1-2.6
    #  Activity: projections
    #  Generation: 2
    #  Dataset: climate-dt
    #  Levtype: sfc

* NetCDF files: the global attributes (same keys, if present) and the
  horizontal resolution (a ``resolution`` attribute, otherwise derived from
  the spacing of the latitude coordinate, e.g. 0.05 deg -> 5km, 0.1 deg -> 10km).

The period of a file comes from the ``Description`` (``from ... to ...``) or,
failing that, from the file name. Anything that cannot be found in the files
falls back to the values in ``catalog_config.yaml`` (e.g. ``realization``) or,
for the model, to the name of the folder the file is in.

Files of the same model folder that share the same model, experiment,
activity, generation, realization and period are put into the same item
folder, together with every documentation file found at the top level of the
input directory (e.g. ``hydromet_output.pdf``).

Usage::

    python stac_hda_hydromet.py [--input appdata] [--config catalog_config.yaml]
    python generate_item_metadata.py
"""

import argparse
import json
import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd
import pystac
import xarray as xr
import yaml

logger = logging.getLogger("stac_hda_hydromet")

STAC_VERSION = "1.1.0"
ITEM_CONFIG_FILE_NAME = "item_config.json"

# Keys that make up the item folder suffix (``__model__experiment__...``), in
# order. Can be overridden with ``additional_property_keys`` in the catalog
# config.
DEFAULT_PROPERTY_KEYS = ["model", "experiment", "generation", "realization",
                         "activity", "resolution"]

# Header / attribute names (lower case, without punctuation) -> property key.
KEY_ALIASES = {
    "model": "model",
    "modelsource": "model",
    "experiment": "experiment",
    "activity": "activity",
    "generation": "generation",
    "realization": "realization",
    "realisation": "realization",
    "resolution": "resolution",
    "dataset": "dataset",
    "levtype": "levtype",
    "hydromet": "hydromet_version",
    "hydrometversion": "hydromet_version",
    "date": "date",
    "description": "description",
}

# Header keys that describe a single file and are not copied to the item.
FILE_ONLY_KEYS = {"date", "description"}

# Nominal resolutions (km) a grid spacing is snapped to.
NOMINAL_RESOLUTIONS_KM = [1, 2.5, 5, 10, 25, 50, 100]
KM_PER_DEGREE = 111.32

DATE_PATTERN = r"(\d{4})_(\d{2})_(\d{2})_T(\d{2})_(\d{2})"

LAT_NAMES = ("lat", "latitude", "lat_center", "y")
LON_NAMES = ("lon", "longitude", "lon_center", "x")


# ---------------------------------------------------------------------------
# Reading metadata from the files
# ---------------------------------------------------------------------------

def normalise_key(key):
    """Map a header or attribute name to the property key used here."""
    simple = re.sub(r"[^a-z0-9]", "", str(key).lower())
    return KEY_ALIASES.get(simple, re.sub(r"[^a-z0-9]+", "_",
                                          str(key).lower()).strip("_"))


def clean_value(value):
    """Turn a metadata value into a clean string (or None if empty)."""
    if value is None:
        return None
    if isinstance(value, (bytes, np.bytes_)):
        value = value.decode()
    if isinstance(value, np.generic):
        value = value.item()
    value = str(value).strip().strip(";,\t ").strip()
    return value or None


def read_csv_header(path):
    """Read the ``# Key: Value`` lines at the top of a HydroMet csv file."""
    metadata = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.startswith("#"):
                break
            # Cells of the header row may be separated by ; , or tabs.
            text = line.lstrip("#").strip().strip(";,\t ").strip()
            if ":" not in text:
                continue
            key, value = text.split(":", 1)
            value = clean_value(value)
            if key.strip() and value is not None:
                metadata[normalise_key(key)] = value
    return metadata


def read_csv_data(path):
    """Read the data part of a HydroMet csv file."""
    dataset = pd.read_csv(path, delimiter=";", comment="#")
    for name in dataset.columns:
        if name.strip().lower() in LAT_NAMES + LON_NAMES:
            dataset[name] = pd.to_numeric(dataset[name], errors="coerce")
    return dataset


def find_column(columns, candidates):
    """Return the first entry of ``columns`` matching one of ``candidates``."""
    lookup = {str(c).strip().lower(): c for c in columns}
    for candidate in candidates:
        if candidate in lookup:
            return lookup[candidate]
    return None


def get_spatial_extent(dataset):
    """Bounding box [lon_min, lat_min, lon_max, lat_max] of a NetCDF dataset
    or a csv DataFrame."""
    names = (list(dataset.columns) if isinstance(dataset, pd.DataFrame)
             else list(dataset.coords) + list(dataset.variables))
    lat = find_column(names, LAT_NAMES)
    lon = find_column(names, LON_NAMES)
    if lat is None or lon is None:
        raise ValueError(f"No latitude/longitude found in {names}")
    return [float(np.nanmin(dataset[lon].values)),
            float(np.nanmin(dataset[lat].values)),
            float(np.nanmax(dataset[lon].values)),
            float(np.nanmax(dataset[lat].values))]


def format_resolution(km):
    """Format a resolution in km the way it is used in item folder names."""
    return f"{km:g}km"


def parse_resolution(value):
    """Parse a resolution attribute such as '5km', '5 km', '0.05 deg' or
    '0.05'. Returns a string like '5km', or None if not understood."""
    match = re.search(r"([\d.]+)\s*(km|m|deg|degree|degrees|°)?",
                      str(value).lower())
    if not match:
        return None
    number, unit = float(match.group(1)), match.group(2)
    if unit == "km":
        return format_resolution(number)
    if unit == "m":
        return format_resolution(number / 1000)
    if unit in ("deg", "degree", "degrees", "°") or number < 1:
        return snap_resolution(number * KM_PER_DEGREE)
    return None


def snap_resolution(km):
    """Snap a grid spacing in km to the nearest nominal resolution."""
    nominal = min(NOMINAL_RESOLUTIONS_KM,
                  key=lambda n: abs(np.log(n) - np.log(km)))
    return format_resolution(nominal)


def get_netcdf_resolution(dataset):
    """Resolution of a NetCDF dataset, e.g. '5km' or '10km'.

    Uses a ``resolution`` global attribute if there is one, otherwise the
    spacing of the latitude coordinate.
    """
    for name, value in dataset.attrs.items():
        if normalise_key(name) == "resolution":
            resolution = parse_resolution(value)
            if resolution:
                return resolution

    lat = find_column(list(dataset.coords) + list(dataset.variables),
                      LAT_NAMES)
    if lat is None:
        return None
    values = np.unique(np.asarray(dataset[lat].values, dtype=float).ravel())
    values = values[np.isfinite(values)]
    if values.size < 2:
        return None
    spacing_deg = float(np.median(np.diff(values)))
    return snap_resolution(spacing_deg * KM_PER_DEGREE)


def parse_period(text):
    """Find '<start> to <end>' dates (YYYY_MM_DD_THH_MM) in a string."""
    if not text:
        return None
    dates = re.findall(DATE_PATTERN, text)
    if len(dates) < 2:
        return None
    start, end = (datetime(*map(int, d)) for d in (dates[0], dates[-1]))
    return start, end


def get_netcdf_period(dataset):
    """Period covered by the time coordinate of a NetCDF dataset, if any."""
    if "time" not in dataset.coords or dataset["time"].size == 0:
        return None
    try:
        times = pd.to_datetime(dataset["time"].values.ravel())
    except (TypeError, ValueError):
        return None
    return times.min().to_pydatetime(), times.max().to_pydatetime()


@dataclass
class DataFile:
    """A HydroMet output file and the metadata read from it."""
    path: str
    filetype: str            # "nc" or "csv"
    folder: str              # folder the file is in, relative to the input
    metadata: dict
    start: datetime
    end: datetime
    bbox: list
    resolution: str = None   # NetCDF only


def read_data_file(path, input_dir):
    """Read metadata, period, bounding box (and resolution) of a file."""
    filename = os.path.basename(path)
    filetype = "nc" if filename.endswith(".nc") else "csv"
    folder = os.path.relpath(os.path.dirname(path), input_dir)

    resolution = None
    if filetype == "nc":
        with xr.open_dataset(path) as dataset:
            # Only the attributes known from the csv header are used: other
            # global attributes (history, Conventions, ...) are not item
            # properties.
            metadata = {normalise_key(k): clean_value(v)
                        for k, v in dataset.attrs.items()}
            metadata = {k: v for k, v in metadata.items()
                        if v is not None and k in KEY_ALIASES.values()}
            bbox = get_spatial_extent(dataset)
            resolution = get_netcdf_resolution(dataset)
            netcdf_period = get_netcdf_period(dataset)
    else:
        metadata = read_csv_header(path)
        bbox = get_spatial_extent(read_csv_data(path))
        netcdf_period = None

    # Resolution is taken from the grid, not from an attribute of the csv.
    metadata.pop("resolution", None)

    period = (parse_period(metadata.get("description"))
              or parse_period(filename)
              or netcdf_period)
    if period is None:
        raise ValueError(
            f"{path}: cannot determine the period. Expected a "
            "'from YYYY_MM_DD_THH_MM to YYYY_MM_DD_THH_MM' description or "
            "file name.")

    return DataFile(path=path, filetype=filetype, folder=folder,
                    metadata=metadata, start=period[0], end=period[1],
                    bbox=bbox, resolution=resolution)


# ---------------------------------------------------------------------------
# Grouping files into items
# ---------------------------------------------------------------------------

@dataclass
class ItemGroup:
    """Files that end up in the same item folder."""
    folder: str
    start_year: int
    end_year: int
    identity: dict
    files: list = field(default_factory=list)


def merge_metadata(files, keys):
    """Values of ``keys`` the files agree on. Conflicting keys are left out
    with a warning."""
    merged = {}
    for key in keys:
        values = {f.metadata[key] for f in files if key in f.metadata}
        if len(values) == 1:
            merged[key] = values.pop()
        elif len(values) > 1:
            logger.warning("Files %s disagree on '%s' (%s); leaving it out.",
                           [os.path.basename(f.path) for f in files], key,
                           sorted(values))
    return merged


def group_files(data_files, identity_keys, defaults):
    """Group the files into items.

    Files in the same folder and period are grouped by their identity
    (model, experiment, ...). A file that lacks some identity keys (e.g. a
    NetCDF without global attributes) joins the one group in its folder and
    period it is compatible with.
    """
    by_period = {}
    for data_file in data_files:
        key = (data_file.folder, data_file.start.year, data_file.end.year)
        by_period.setdefault(key, []).append(data_file)

    groups = []
    for (folder, start_year, end_year), files in sorted(by_period.items()):

        def identity_of(data_file):
            identity = {}
            for key in identity_keys:
                value = data_file.metadata.get(key)
                if value is None and key == "model":
                    # Fall back on the name of the folder the file is in.
                    value = os.path.basename(folder) if folder != "." else None
                if value is None:
                    value = defaults.get(key)
                if value is not None:
                    identity[key] = str(value)
            return identity

        complete, partial = [], []
        for data_file in files:
            identity = identity_of(data_file)
            (complete if len(identity) == len(identity_keys)
             else partial).append((data_file, identity))

        local_groups = {}
        for data_file, identity in complete:
            key = tuple(identity[k] for k in identity_keys)
            local_groups.setdefault(key, ItemGroup(
                folder, start_year, end_year, identity)).files.append(
                    data_file)

        for data_file, identity in partial:
            matches = [g for g in local_groups.values()
                       if all(g.identity[k] == v for k, v in identity.items())]
            if len(matches) == 1:
                matches[0].files.append(data_file)
                continue
            missing = [k for k in identity_keys if k not in identity]
            if not matches:
                raise ValueError(
                    f"{data_file.path}: no value found for {missing}. Add "
                    "them to the file's header/attributes or set a default "
                    "in the catalog config.")
            raise ValueError(
                f"{data_file.path}: no value found for {missing} and it "
                f"could belong to {len(matches)} items in the same folder "
                "and period. Add them to the file's header/attributes.")

        groups.extend(local_groups.values())
    return groups


def resolve_resolution(group, all_files, default):
    """Resolution of an item: from its NetCDF files, else from the other
    NetCDF files of the same folder, else the default from the config."""
    resolutions = {f.resolution for f in group.files if f.resolution}
    source = "its NetCDF files"
    if not resolutions:
        resolutions = {f.resolution for f in all_files
                       if f.resolution and f.folder == group.folder}
        source = f"the NetCDF files in '{group.folder}'"
    if len(resolutions) == 1:
        return resolutions.pop()
    if len(resolutions) > 1:
        raise ValueError(
            f"Item {group.identity} ({group.start_year}-{group.end_year}): "
            f"{source} have different resolutions {sorted(resolutions)}.")
    if default is not None:
        logger.warning("Item %s (%s-%s): no NetCDF file to read the "
                       "resolution from; using '%s' from the config.",
                       group.identity, group.start_year, group.end_year,
                       default)
        return str(default)
    raise ValueError(
        f"Item {group.identity} ({group.start_year}-{group.end_year}): "
        "no NetCDF file to read the resolution from and no 'resolution' in "
        "the config.")


# ---------------------------------------------------------------------------
# Writing data folders and STAC metadata
# ---------------------------------------------------------------------------

def union_bbox(bboxes):
    return [min(b[0] for b in bboxes), min(b[1] for b in bboxes),
            max(b[2] for b in bboxes), max(b[3] for b in bboxes)]


def item_period(group):
    """Item period: whole years from the first to the last year of data."""
    return (datetime(group.start_year, 1, 1, 0, 0, 0),
            datetime(group.end_year, 12, 31, 23, 0, 0))


def item_folder_name(collection_id, start, end, properties, property_keys):
    suffix = "".join(f"__{properties[k]}" for k in property_keys)
    return (f"{collection_id}_{start:%Y%m%dT%H%M%S}_{end:%Y%m%dT%H%M%S}"
            f"{suffix}")


def copy_if_changed(src, dest_dir):
    """Copy ``src`` into ``dest_dir`` unless an identical copy is there."""
    dest = os.path.join(dest_dir, os.path.basename(src))
    if (os.path.exists(dest)
            and os.path.getsize(dest) == os.path.getsize(src)
            and os.path.getmtime(dest) >= os.path.getmtime(src)):
        return
    shutil.copy2(src, dest)


def write_item_config(item_dir, bbox, properties):
    """Write item_config.json with the bbox and extra item properties."""
    config = {"bbox": bbox}
    if properties:
        config["properties"] = properties
    with open(os.path.join(item_dir, ITEM_CONFIG_FILE_NAME), "w") as f:
        json.dump(config, f, indent=4)


def write_collection_config(collection_id, metadata_dir, property_keys):
    """Write the top level collection_config.json."""
    config = {
        "id": collection_id,
        "item_asset_ignore_list": [ITEM_CONFIG_FILE_NAME],
        "item_folder_level": "YYYY",
        "thumbnail_regex": "^thumbnail",
        "overview_regex": "^overview",
        "additional_property_keys": property_keys,
    }
    with open(os.path.join(metadata_dir, "collection_config.json"), "w") as f:
        json.dump(config, f, indent=4)


def update_cube_extents(cube_dimensions, spatial_extent, temporal_extent):
    """Set the lat/lon/time extents of the datacube to the actual data."""
    cube_dimensions = json.loads(json.dumps(cube_dimensions))
    for name, dimension in cube_dimensions.items():
        if dimension.get("type") == "spatial" and dimension.get("axis") == "x":
            dimension["extent"] = [spatial_extent[0], spatial_extent[2]]
        elif dimension.get("type") == "spatial" and dimension.get("axis") == "y":
            dimension["extent"] = [spatial_extent[1], spatial_extent[3]]
        elif name == "time":
            dimension["extent"] = [f"{t:%Y-%m-%dT%H:%M:%SZ}"
                                   for t in temporal_extent]
    return cube_dimensions


def create_stac_collection(output_path, spatial_extent, temporal_extent,
                           config, parameters):
    """Create the STAC Collection from the catalog config and save it."""
    extra_fields = {}
    if config.get("short_description"):
        extra_fields["dedl:short_description"] = config["short_description"]
    if config.get("publications"):
        extra_fields["sci:publications"] = config["publications"]
    if "cube:dimensions" in parameters:
        extra_fields["cube:dimensions"] = update_cube_extents(
            parameters["cube:dimensions"], spatial_extent, temporal_extent)
    if "cube:variables" in parameters:
        extra_fields["cube:variables"] = parameters["cube:variables"]

    collection = pystac.Collection(
        id=config["id"],
        title=config.get("title"),
        description=config.get("description", ""),
        stac_extensions=config.get("stac_extensions", []),
        extent=pystac.Extent(
            spatial=pystac.SpatialExtent([spatial_extent]),
            temporal=pystac.TemporalExtent([list(temporal_extent)]),
        ),
        license=config.get("license", "other"),
        keywords=config.get("keywords"),
        providers=[pystac.Provider(**p) for p in config.get("providers", [])],
        summaries={},
        extra_fields=extra_fields,
    )

    for link in config.get("links", []):
        collection.add_link(pystac.Link(
            rel=link["rel"], target=link["href"],
            media_type=link.get("type"), title=link.get("title")))

    for key, asset in config.get("assets", {}).items():
        collection.add_asset(key, pystac.Asset(
            href=asset["href"], media_type=asset.get("type"),
            roles=asset.get("roles"), title=asset.get("title")))

    collection.save_object(dest_href=output_path)
    logger.info("Collection saved to %s", output_path)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def find_files(input_dir):
    """Data files (*.nc, *.csv) in the sub folders of ``input_dir`` and
    documentation files directly in ``input_dir``."""
    data_files, documentation = [], []
    for root, dirs, files in os.walk(input_dir):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(root, name)
            if name.startswith("."):
                continue
            if root == input_dir:
                documentation.append(path)
            elif name.endswith((".nc", ".csv")):
                data_files.append(path)
    return data_files, documentation


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--input", default="appdata",
                        help="Folder with the documentation and one sub "
                             "folder per model with the HydroMet output "
                             "(default: appdata)")
    parser.add_argument("--config", default="catalog_config.yaml",
                        help="Collection metadata (default: "
                             "catalog_config.yaml)")
    parser.add_argument("--parameters", default="parameters.json",
                        help="Datacube dimensions and variables (default: "
                             "parameters.json)")
    parser.add_argument("--output", default=".",
                        help="Folder to create the collection folder in "
                             "(default: current folder)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Only print the items that would be created")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    pystac.version.set_stac_version(STAC_VERSION)

    with open(args.config, "r") as f:
        config = yaml.safe_load(f)
    with open(args.parameters, "r") as f:
        parameters = json.load(f)

    collection_id = config["id"]
    property_keys = config.get("additional_property_keys",
                               DEFAULT_PROPERTY_KEYS)
    identity_keys = [k for k in property_keys if k != "resolution"]
    defaults = {k: config[k] for k in property_keys if k in config}

    input_dir = os.path.normpath(args.input)
    data_paths, documentation = find_files(input_dir)
    if not data_paths:
        raise SystemExit(f"No .nc or .csv files found in the sub folders of "
                         f"'{input_dir}'.")
    data_files = [read_data_file(p, input_dir) for p in data_paths]
    groups = group_files(data_files, identity_keys, defaults)

    coll_dir = os.path.join(args.output, collection_id)
    metadata_dir = os.path.join(coll_dir, "metadata")
    data_dir = os.path.join(coll_dir, "data")
    if not args.dry_run:
        os.makedirs(os.path.join(metadata_dir, "items"), exist_ok=True)
        os.makedirs(data_dir, exist_ok=True)

    all_bboxes, all_periods = [], []
    for group in groups:
        properties = dict(group.identity)
        if "resolution" in property_keys:
            properties["resolution"] = resolve_resolution(
                group, data_files, config.get("resolution"))
        start, end = item_period(group)
        name = item_folder_name(collection_id, start, end, properties,
                                property_keys)
        bbox = union_bbox([f.bbox for f in group.files])

        # Other metadata the files agree on (e.g. dataset, levtype,
        # hydromet_version) becomes an item property.
        extra_keys = sorted({k for f in group.files for k in f.metadata}
                            - set(property_keys) - FILE_ONLY_KEYS)
        extra_properties = merge_metadata(group.files, extra_keys)

        logger.info("Item %s: %s", name,
                    [os.path.basename(f.path) for f in group.files])
        all_bboxes.append(bbox)
        all_periods.append((start, end))
        if args.dry_run:
            continue

        item_dir = os.path.join(data_dir, f"{start:%Y}", name)
        os.makedirs(item_dir, exist_ok=True)
        for path in [f.path for f in group.files] + documentation:
            copy_if_changed(path, item_dir)
        write_item_config(item_dir, bbox, extra_properties)

    spatial_extent = union_bbox(all_bboxes)
    temporal_extent = (min(p[0] for p in all_periods),
                       max(p[1] for p in all_periods))
    logger.info("Collection extent: %s, %s - %s", spatial_extent,
                *temporal_extent)
    if args.dry_run:
        return

    create_stac_collection(os.path.join(metadata_dir, "collection.json"),
                           spatial_extent, temporal_extent, config,
                           parameters)
    write_collection_config(collection_id, metadata_dir, property_keys)


if __name__ == "__main__":
    main()
