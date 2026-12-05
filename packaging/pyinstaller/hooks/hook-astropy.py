from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

# The default hook also collects Astropy's test suites and unrelated subpackages.
datas = collect_data_files("astropy", excludes=["**/tests/**", "**/test_*/**", "visualization/**"])
datas += copy_metadata("astropy")
# PLY opens these generated tables by filesystem path.
datas += collect_data_files(
    "astropy", include_py_files=True,
    includes=["units/format/*_lextab.py", "units/format/*_parsetab.py"],
)
hiddenimports = collect_submodules("astropy.constants", filter=lambda name: ".tests" not in name)
hiddenimports += [
    "astropy.coordinates.builtin_frames",
    "astropy.io.fits.hdu.compressed._compression",
    "astropy.units.format.cds",
    "astropy.units.format.fits",
    "astropy.units.format.ogip",
    "astropy.units.format.vounit",
    "jplephem.spk",
    "numpy.lib.recfunctions",
]
