# Open questions

- **Name and domain:** is `better_heating` the final integration domain?
- **Licence:** permissive (MIT) or copyleft (AGPL)? Decide before code is written.
- **Control target:** which BSB-LAN parameter should be written for a circuit (room setpoint, operating mode, heating-curve shift)? Needs investigation on the real installation.
- **Demand signal:** how to combine room demand into a circuit demand (any room, weighted, share of rooms)?
- **Hot water circuit:** model it from the start even though it is not installed yet?
- **Detection of BSB-LAN:** which metadata is available in Home Assistant to propose mappings?
- **Learning scope:** which models are meaningful with the available data (outdoor temperature, flow, demand, runtime)?
- **Gas consumption data:** is energy or gas consumption available for the learning loop?
- **Safety limits:** which defaults and which fallback behaviour are acceptable?
- **Frontend technology:** panel framework and build setup.
- **Testing:** how to capture and replay recorded data from a real installation.
- **Minimum Home Assistant version.**
