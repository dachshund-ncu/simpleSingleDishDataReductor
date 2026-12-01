"""Serialize reduced spectra using the existing output filenames and FITS schema."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from astropy.io import fits


def observation_stem(obs) -> str:
    return f"{obs.scans[0].sourcename}_{str(round(obs.mjd, 3)).replace('.', '')}"


def publish(filename: str | Path, write, *, overwrite=True) -> str:
    """Publish a complete file, optionally requiring an unoccupied destination."""
    destination = Path(filename)
    with TemporaryDirectory(dir=destination.parent) as directory:
        temporary = Path(directory) / destination.name
        write(temporary)
        if overwrite:
            os.replace(temporary, destination)
        else:
            os.link(temporary, destination)
    return str(filename)


def write_json(filename: str | Path, payload: list | dict, *, overwrite=True) -> str:
    def write(path: Path) -> None:
        with path.open("w") as stream:
            json.dump(payload, stream, indent=4)

    return publish(filename, write, overwrite=overwrite)


def write_fits(obs, spectra, bbcs, frequency_grids, velocity_grids, coefficients, matches,
               provenance=None, *, destination=None, overwrite=True) -> str:
    unit = 'K' if coefficients['LHC'] is None else 'Jy'
    columns = [
        fits.Column(name=f'Pol {index}', format='E', unit=unit, array=spectrum[::-1])
        for index, spectrum in enumerate(spectra, start=1)
    ]
    table = fits.BinTableHDU.from_columns(columns)
    add_spectral_header(table.header, obs, bbcs, frequency_grids, velocity_grids, coefficients, matches, provenance)
    with fits.HDUList([primary_hdu(), table]) as hdus:
        return publish(destination if destination is not None else observation_stem(obs) + '.fits',
                       hdus.writeto, overwrite=overwrite)


def primary_hdu():
    hdr = fits.Header()
    hdr['ORIGIN']   = ('TCfA    '             , "Torun Centre for Astronomy" )
    hdr['SOFTWARE'] = ('MYLOVE  '             , "16k channel Autocorrelator Spectrometer")
    hdr['VERSION']  = ('1.0  '             , "Software release version.")
    hdr['AUTHOR']   = ('Michal Durjasz (TCfA)', "Software author.")
    hdr['CONTACT']  = ('md@astro.umk.pl'    , "Contact to software author.")
    primaryHDU = fits.PrimaryHDU(header=hdr)
    return primaryHDU

def add_spectral_header(hdr, obs, bbcs, frequency_grids, velocity_grids, coefficients, matches, provenance=None):
    fscan = obs.scans[0]
    hdr['AUTHOR'] = ('Michal Durjasz')
    hdr['INSTRUME'] = ('MYLOVE')
    hdr['TELESCOP'] = ('RT4     ')
    hdr['ORIGIN'] = ('TRAO    ')
    hdr['OBSERVER'] = ('Michal Durjasz')
    hdr['OBJECT'] = (fscan.sourcename, 'Name of the observed object')
    hdr['EQUINOX'] = (2000.0, 'Equinox of celestial coordinate system')
    strRA, strDEC = format_coordinates(fscan)
    hdr['SRC_RA'] = (strRA, 'RA of source')
    hdr['SRC_DEC'] = (strDEC, 'DEC of source')
    hdr['DATE-OBS'] = (fscan.isotime, 'Format: \'yyyy-mm-ddTHH:MM:SS[.sss]\'')
    bbc_index = bbcs[0] - 1
    rest = float(fscan.rest[bbc_index])
    frequencies = frequency_grids[bbc_index]
    velocities = velocity_grids[bbc_index, ::-1]
    hdr['HIERARCH GRIDMATCH'] = (matches, 'LHC and RHC spectral grids match')
    if not matches:
        hdr.add_history('Shared spectral coordinates use the LHC reference grid.')
        hdr.add_history('No spectral alignment or resampling was performed.')
    hdr['FREQ'] = (rest * 1e6, 'Rest frequency in Hz')
    hdr['FRQ_BEG'] = (frequencies[0], 'Frequency of first FITS row [MHz]')
    hdr['FRQ_MID'] = ((frequencies[0] + frequencies[-1]) / 2, 'Center frequency [MHz]')
    hdr['FRQ_END'] = (frequencies[-1], 'Frequency of last FITS row [MHz]')
    hdr['FRQ_RANG'] = (frequencies[-1] - frequencies[0], 'Bandwidth [MHz]')
    hdr['VEL_BEG'] = (velocities[0], 'Radio LSR velocity of first FITS row [km/s]')
    hdr['VEL_END'] = (velocities[-1], 'Radio LSR velocity of last FITS row [km/s]')
    hdr['VSYS'] = (float(fscan.vlsr[bbc_index]), 'System velocity in km/s.')
    hdr['DOPP_VSU'] = (0.0, 'Suns velocity')
    hdr['DOPP_VOB'] = (0.0, 'Observers velocity.')
    hdr['DOPP_VTO'] = (0.0, 'Finall Doppler velocity for source')
    hdr['RESTFRQ'] = rest * 1e6
    # --------------- UWAGI MOLEKUŁY ---------
    if rest < 6034.0:
        hdr['MOLECULE'] = 'exOH 6031'
    elif rest > 6034.0 and rest < 6100.0:
        hdr['MOLECULE'] = 'exOH 6035'
    elif rest > 6100.0 and rest < 7000.0:
        hdr['MOLECULE'] = 'CH3OH 6668'
    elif rest > 7000.0 and rest < 13000.0:
        hdr['MOLECULE'] = 'CH3OH 12178'
    else:
        hdr['MOLECULE'] = 'H20 22235'
    # -------------------------------------------------
    hdr['TIME'] = fscan.isotime,
    hdr['AZ'] = round(fscan.AZ,4)
    hdr['Z'] = round(90.0 - fscan.EL,4)
    hdr['SCAN_TYP'] = 'FINAL   '
    for column, (pol, bbc) in enumerate(zip(('LHC', 'RHC'), bbcs), start=1):
        index = bbc - 1
        frequency = frequency_grids[index]
        velocity = velocity_grids[index]
        hdr[f'BBC{column}'] = (bbc, f'{pol} converter number (one-based)')
        hdr[f'FREQ{column}'] = (float(fscan.rest[index]) * 1e6, f'{pol} rest frequency [Hz]')
        hdr[f'FRQ_MIN{column}'] = (float(frequency.min()), f'{pol} minimum frequency [MHz]')
        hdr[f'FRQ_MAX{column}'] = (float(frequency.max()), f'{pol} maximum frequency [MHz]')
        hdr[f'VEL_MIN{column}'] = (float(velocity.min()), f'{pol} minimum radio LSR velocity [km/s]')
        hdr[f'VEL_MAX{column}'] = (float(velocity.max()), f'{pol} maximum radio LSR velocity [km/s]')
        hdr[f'CALCOEF{column}'] = (coefficients[pol], f'{pol} calibration factor [Jy/K]')
        source = (provenance or {}).get(pol)
        method = 'NONE' if coefficients[pol] is None else (source.method if source else 'MANUAL')
        hdr[f'CALMETH{column}'] = (method, f'{pol} calibration method')
        if source is not None and source.epochs is not None and method != 'NONE':
            # Long string values use FITS CONTINUE where necessary.
            identity = (source.table or 'UNKNOWN').encode('ascii', 'backslashreplace').decode('ascii')
            hdr[f'CALTAB{column}'] = identity
            hdr[f'CALSHA{column}'] = source.checksum or 'UNKNOWN'
            hdr[f'CALGEN{column}'] = source.generation or 'UNKNOWN'
            hdr[f'CALOBS{column}'] = (source.observation_mjd, 'Observation epoch used [MJD]')
            hdr[f'CALMJD{column}A'] = (source.epochs[0], 'Lower calibration epoch [MJD]')
            hdr[f'CALMJD{column}B'] = (source.epochs[1], 'Upper calibration epoch [MJD]')

    hdr['TSYS1'] = (float(fscan.tsys[bbcs[0]-1]) / 1000.0, 'Measured Tsys pol 1')
    hdr['TSYS2'] = (float(fscan.tsys[bbcs[1]-1]) / 1000.0, 'Measured Tsys pol 2')


def format_coordinates(fscan):
    str_rah = pad_coordinate(str(fscan.rah))
    str_ram = pad_coordinate(str(fscan.ram))
    str_ras = pad_coordinate(str(fscan.ras))

    str_decd = pad_coordinate(str(fscan.decd))
    str_decm = pad_coordinate(str(fscan.decm))
    str_decs = pad_coordinate(str(fscan.decs))
    # '06h08m53s'
    # '21d38m29s'
    strRA = str_rah + 'h' + str_ram + 'm' + str_ras + 's'
    strDEC = str_decd + 'd' + str_decm + 'm' + str_decs + 's'
    return strRA, strDEC

def pad_coordinate(napis):
    if napis[0] != '-':
        if len(napis) == 1:
            napis = '0' + napis
        return napis
    else:
        if len(napis) == 2:
            napis = napis[0] + '0' + napis[1]
        return napis

