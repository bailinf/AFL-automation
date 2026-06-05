import os
import sys
import time
import pathlib
import warnings
import json
import pandas as pd

import lazy_loader as lazy ## lazy_loader?
import numpy as np
import xarray as xr

from AFL.automation.APIServer.Driver import Driver

epics = lazy.load("epics", require="AFL-automation[neutron-scattering]")
### 1. status check/test for each steps via API call  2.data collection, auto average, reduction and radiation dmg warning

class APSbioSAXS(Driver):
    defaults = {}
    defaults["default_exptime"] = 1.0
    defaults["default_imageNum"] = 40
    defaults["default_expperiod"] = 1.0
    defaults["default_period_type"] = 3

    def __init__(self, overrides=None):

        '''
        connect to spec ## from Xiaobing code

        '''
        
        self.app = None
        Driver.__init__(self, name="APSbioSAXS", defaults=self.gather_defaults(), overrides=overrides)

        sys.path.append(os.path.abspath("/home/beams15/S12STAFF/spec/install/spec_6.06.11_ce74_x64_APS/splot/"))

        if sys.version_info[0] == 2:
            from SpecClient import SpecCommand
        else:
            from SpecClient2 import SpecCommand        

        self.spec = SpecCommand.SpecCommandA('', 'purple.xray.aps.anl.gov:spec12IDB')

        self.__instrument_name__ = '12id.b instrument'
        
        self.status_txt = 'Just started...'#??

    '''
    takeshot(exposure) config
    '''

    def build_takeshot_command(self, filename, exptime, imageNum, expPeriod, periodType=3):
        cmd = f"takeshot {filename} {exptime}" ##cmd = "takeshot %s %s" % (filename, str(exptime))

        if imageNum > 1:
            cmd = cmd + " " + str(imageNum)## cmd = cmd + spcace +string of imageNum

            if periodType == 2:
                cmd = cmd + " " + str(exptime + 0.04)

            elif periodType == 3:
                if expPeriod < exptime + 0.04:
                    expPeriod = expPeriod + exptime
                cmd = cmd + " " + str(expPeriod)

            else:
                cmd = cmd + " " + str(exptime + 0.5)
        else:
            cmd += " 1 1"

        return cmd
    
    '''
    AFL API call
    '''
    def _read_avg_file(self, path):
        df = pd.read_csv(path, sep=r"\s+", skiprows=8, comment="#", names=["q", "I", "dI"])
        ds = df.set_index("q").to_xarray()
        return ds

    @Driver.quickbar(qb={"button_text": "Expose"})
    def expose(self, filename, exptime=None, imageNum=None, expPeriod=None, periodType=None):
        #default values for exptime, imageNum, expPeriod, periodType are set in the config and can be overridden by the user input
        if exptime is not None:
            self.config["default_exptime"] = float(exptime)
        if imageNum is not None:
            self.config["default_imageNum"] = int(imageNum)
        if expPeriod is not None:
            self.config["default_expperiod"] = float(expPeriod)
        if periodType is not None:
            self.config["default_period_type"] = int(periodType)
        
        # use the current config values to build the command
        exptime = float(self.config["default_exptime"])
        imageNum = int(self.config["default_imageNum"])
        expPeriod = float(self.config["default_expperiod"])
        periodType = int(self.config["default_period_type"])

        cmd = self.build_takeshot_command(filename, exptime, imageNum, expPeriod, periodType)

        self.status_txt = f"Running SPEC command: {cmd}"###??
        if self.app is not None:
            self.app.logger.debug(self.status_txt)

        self.spec.executeCommand(cmd)

        wait_time = imageNum * (expPeriod+0.5)
        print(f"Calculated wait_time is {wait_time} seconds.")
        if self.app is not None:
            self.app.logger.info(f"Calculated wait_time is {wait_time} seconds.")
        deadline = time.time() + wait_time
        while time.time() < deadline:
            remaining = deadline - time.time()
            self.status_txt = f"Waiting for data, {remaining:.0f} seconds left"
            time.sleep(min(5, remaining))

        ## track and read the SAXS average file via PV
        avg_path = pathlib.Path(epics.caget("12idb:saxs:avgFile", as_string=True).strip())
        ds = self._read_avg_file(avg_path)
        ds.attrs["filename"] = filename
        ds.attrs["spec_command"] = cmd
        ds.attrs["avg_file"] = str(avg_path)
        ds.attrs["avg_filename"] = avg_path.name
        ds.attrs["exptime"] = exptime
        ds.attrs["imageNum"] = imageNum
        ds.attrs["expPeriod"] = expPeriod

        self.status_txt = "Ready for next exposure"##???
        return ds
  
    def status(self):
        return [self.status_txt]


if __name__ == "__main__":
    from AFL.automation.shared.launcher import *
