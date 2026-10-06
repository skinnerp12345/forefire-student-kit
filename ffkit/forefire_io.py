"""
Writer for ForeFire's landscape file, `data.nc`.

Ported from ForeFire's own tools/preprocessing/prealCF2Case.py
(FiretoNC / addFieldToNcFile), GPL-3.0-or-later. Copied rather than imported
because the upstream module uses a package-relative import we don't need.
Logic is unchanged.

data.nc schema (ForeFire "FF.1.0"):
  - `domain` : scalar char variable whose ATTRIBUTES describe the domain:
      SWx, SWy, Lx, Ly  -- a LOCAL Cartesian frame in meters. In this kit
                           SWx = SWy = 0 always (see docs/06_known_issues.md,
                           "Coordinate frame"); Lx, Ly = domain width/height.
      BBoxWSEN          -- "W,S,E,N" WGS84 bounding box. ForeFire uses it only
                           to convert local meters <-> lon/lat, LINEARLY:
                           lon = W + x * (E - W) / Lx,  lat = S + y * (N - S) / Ly
      t0, Lt            -- start time and length (s) of the simulation window.
  - `parameters` : scalar char variable; attrs date/duration/refYear/...
  - `fuel` (int32) and `altitude` (float32): 4-D (NT, NZ, NY, NX) grids,
      NT = NZ = 1 for static maps. Row 0 is the SOUTH edge. `fuel` values are
      looked up in the `Index` column of fuels.csv.
"""
import numpy as np
import netCDF4 as nc4


def addFieldToNcFile(ncfile, field, fieldname, typeName, dvartype):
    sp = np.shape(field)
    if len(sp) == 2:
        ncfile.createDimension('%sNX' % fieldname, sp[1])
        ncfile.createDimension('%sNY' % fieldname, sp[0])
        ncfile.createDimension('%sNZ' % fieldname, 1)
        ncfile.createDimension('%sNT' % fieldname, 1)
    elif len(sp) == 3:
        ncfile.createDimension('%sNX' % fieldname, sp[2])
        ncfile.createDimension('%sNY' % fieldname, sp[1])
        ncfile.createDimension('%sNZ' % fieldname, sp[0])
        ncfile.createDimension('%sNT' % fieldname, 1)
    elif len(sp) == 4:
        ncfile.createDimension('%sNX' % fieldname, sp[3])
        ncfile.createDimension('%sNY' % fieldname, sp[2])
        ncfile.createDimension('%sNZ' % fieldname, sp[1])
        ncfile.createDimension('%sNT' % fieldname, sp[0])
    else:
        raise ValueError("field %s has unsupported ndim=%d" % (fieldname, len(sp)))

    variable = ncfile.createVariable(
        fieldname, dvartype,
        ('%sNT' % fieldname, '%sNZ' % fieldname, '%sNY' % fieldname, '%sNX' % fieldname),
    )
    if len(sp) == 4:
        variable[:, :, :, :] = field
    elif len(sp) == 3:
        variable[0, :, :, :] = field
    elif len(sp) == 2:
        variable[0, 0, :, :] = field

    variable.type = typeName
    return variable


def FiretoNC(filename, domainProperties, parametersProperties, fuelModelMap,
             elevation=None, wind=None, fluxModelMap=None):
    ncfile = nc4.Dataset(filename, 'w', format='NETCDF3_CLASSIC')
    ncfile.version = "FF.1.0"

    domain = ncfile.createVariable('domain', 'S1', ())
    domain.type = "domain"
    for key, value in domainProperties.items():
        setattr(domain, key, value)

    parameters = ncfile.createVariable('parameters', 'S1', ())
    parameters.type = "parameters"
    if parametersProperties is not None:
        for key, value in parametersProperties.items():
            setattr(parameters, key, value)

    if fuelModelMap is not None:
        addFieldToNcFile(ncfile, fuelModelMap, 'fuel', 'fuel', 'i4')

    if elevation is not None:
        addFieldToNcFile(ncfile, elevation, 'altitude', 'data', 'f4')

    if wind is not None:
        addFieldToNcFile(ncfile, wind, 'wind', 'data', 'f4')

    if fluxModelMap is not None:
        for fMap in fluxModelMap:
            fVar = addFieldToNcFile(ncfile, fMap["data"], fMap["name"], 'flux', 'i4')
            for entry in fMap["table"].keys():
                setattr(fVar, "model%dname" % fMap["table"][entry], entry)
            fVar.indices = np.array(list(fMap["table"].values()), dtype='i4')

    ncfile.sync()
    ncfile.close()
