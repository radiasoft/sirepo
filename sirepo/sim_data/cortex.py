"""simulation data operations

:copyright: Copyright (c) 2025 RadiaSoft LLC.  All Rights Reserved.
:license: http://www.apache.org/licenses/LICENSE-2.0.html
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
import re
import sirepo.sim_data
import sirepo.srtime
import sirepo.util


class SimData(sirepo.sim_data.SimDataBase):
    #: openmc-pathway-analysis inputs of a run, in the summary zip and
    #: stored with the material's other sim files (material_db.cortexdb_path)
    PATHWAY_FILES = PKDict(
        chain="bluemira_chain.xml",
        # the material's layer in the material map, written by the run
        layer="pathway_layer.txt",
        material_map="cell_material_map.csv",
        results="depletion_results.h5",
    )

    #: prefix of the lib files of staged pathway inputs, see `pathway_lib_file`
    PATHWAY_LIB_PREFIX = "pathway-"

    #: json of the sim summary inside the summary zip
    SUMMARY_JSON = "summary.json"

    SUMMARY_GLOB = "*-summary.zip"

    @classmethod
    def fixup_old_data(cls, data, qcall, **kwargs):
        cls._init_models(data.models)

    @classmethod
    def pathway_lib_file(cls, stamp, key):
        """Lib file a pathway input of a run is staged to for the agent

        Args:
            stamp (str): identifies the run's inputs, see sim_api.cortex
            key (str): key of `PATHWAY_FILES`
        Returns:
            str: basename in the user's lib dir
        """
        return f"{cls.PATHWAY_LIB_PREFIX}{stamp}-{cls.PATHWAY_FILES[key]}"

    @classmethod
    def parts_from_summary_file(cls, filename):
        """Parse a name from `summary_file_from_parts`

        Returns:
            tuple: report, material_id or None if filename isn't a summary file
        """
        if m := re.search(r"^(.*?)-(\d+)-summary\.zip$", filename):
            return m.group(1), int(m.group(2))
        return None

    @classmethod
    def summary_file_from_parts(cls, report, material_id):
        """Zip of the summary json, and the png and hdf5 files of a sim"""
        return f"{report}-{material_id}-summary.zip"

    @classmethod
    def _compute_model(cls, analysis_model, *args, **kwargs):
        return analysis_model

    @classmethod
    def _lib_file_basenames(cls, data):
        return []
