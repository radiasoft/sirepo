"""test cortexDb stat_image and load_output_zip check access and names

:copyright: Copyright (c) 2026 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

_MODEL = "hcpbSlabAnimation"


def test_output_access(fc):
    from pykern import pkio, pkunit
    from pykern.pkcollections import PKDict
    from sirepo.sim_api.cortex import material_db
    import io
    import zipfile

    def _error(op_name, **kwargs):
        r = _send(op_name, **kwargs)
        pkunit.pkok("error" in r, "no error op_name={} reply={}", op_name, r)
        return r.error.value

    def _send(op_name, **kwargs):
        return fc.sr_post(
            "cortexDb",
            PKDict(
                op_name=op_name,
                op_args=PKDict(
                    material_id=m,
                    is_public=False,
                    modelName=_MODEL,
                ).pkupdate(kwargs),
            ),
        )

    m = fc.sr_post(
        "cortexDb",
        data=PKDict(op_name="insert_material", op_args=PKDict()),
        file_handle=pkunit.data_dir().join("input.xlsx").open("rb"),
    ).op_result.material_id
    d = pkio.mkdir_parent(material_db.cortexdb_path(m, _MODEL))
    d.join("tbr.png").write_binary(b"\x89PNG")
    # outside the material's directories
    material_db.cortexdb_path(m).dirpath().join("secret.png").write_binary(b"x")
    pkunit.pkeq(b"\x89PNG", bytes(_send("stat_image", stat="tbr").op_result.image))
    pkunit.pkeq(
        ["tbr.png"],
        zipfile.ZipFile(
            io.BytesIO(bytes(_send("load_output_zip").op_result.zipfile))
        ).namelist(),
    )
    for k in (
        PKDict(stat="../../secret"),
        PKDict(stat="tbr", modelName=".."),
        PKDict(stat="tbr", modelName="notAModel"),
        PKDict(stat="secret", material_id=f"{m}/.."),
    ):
        pkunit.pkre("internal error|Not Found", _error("stat_image", **k))
    for k in (PKDict(modelName=".."), PKDict(material_id="..")):
        pkunit.pkre("internal error|Not Found", _error("load_output_zip", **k))
    # private material, not viewable as public
    pkunit.pkeq("Not Found", _error("stat_image", stat="tbr", is_public=True))
    # another user's material
    fc.sr_logout()
    fc.sr_login_as_guest()
    pkunit.pkeq("Not Found", _error("stat_image", stat="tbr"))
    pkunit.pkeq("Not Found", _error("load_output_zip"))
