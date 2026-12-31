/**
 * Train Tracker — Home Assistant Sidebar Panel
 * Native Web Component (no build step required), styled with HA theme tokens.
 */

// UK National Rail station CRS lookup for Live Trains autocomplete.
// Format: [CRS, Name] — sorted by name.
const LIVE_STATIONS = [
  ["ABW","Abbey Wood"],["ACN","Acton Main Line"],["ACT","Acton Central"],
  ["ADM","Adisham"],["ADN","Addlestone"],["ASN","Addlestone"],["AGT","Agate"],
  ["AHD","Ashtead"],["AIG","Aigburth"],["AIN","Aintree"],["ALF","Alfreton"],
  ["ALM","Altrincham"],["ALV","Alvechurch"],["AND","Andover"],["ANF","Anfield"],
  ["ANG","Angmering"],["ANK","Anniesland"],["APD","Apperley Bridge"],
  ["ARD","Ardrossan Harbour"],["ARG","Ardgay"],["ARL","Arlesey"],
  ["ASF","Ashford (Surrey)"],["ASI","Ashington"],["ASK","Askam"],
  ["ATE","Attercliffe Road"],["ATT","Attleborough"],["AVF","Avoncliff"],
  ["AYH","Aylesbury"],["AYL","Aylesbury Vale Parkway"],
  ["BAB","Bamber Bridge"],["BAD","Badminton"],["BAI","Baildon"],
  ["BAL","Balham"],["BAN","Bangor (Gwynedd)"],["BAR","Barking"],
  ["BAS","Basingstoke"],["BAT","Bath Spa"],["BAW","Barnham"],
  ["BBN","Blackburn"],["BBW","Bletchley"],["BCH","Birchwood"],
  ["BCN","Bracknell"],["BDI","Bradford Interchange"],["BDM","Birkenhead"],
  ["BDQ","Bradford Forster Square"],["BEF","Belford"],["BEL","Belfast"],
  ["BEM","Bermuda Park"],["BEN","Benfleet"],["BER","Berwick-upon-Tweed"],
  ["BEU","Beumlah"],["BEX","Bexhill"],["BFR","London Blackfriars"],
  ["BGN","Burgess Hill"],["BHM","Birmingham New Street"],
  ["BHO","Birmingham Moor Street"],["BHV","Birmingham Hall Green"],
  ["BIL","Billericay"],["BIM","Birchington-on-Sea"],["BIS","Bishop's Stortford"],
  ["BKG","Bookham"],["BKH","Blackheath"],["BKL","Birkdale"],
  ["BKM","Beckenham Junction"],["BKN","Blackfriars Bridge"],
  ["BLD","Blandford Forum"],["BLE","Bletchingley"],
  ["BLV","Bellevue"],["BMH","Bournemouth"],["BMO","Brockenhurst"],
  ["BMS","Bromley South"],["BMT","Bromsgrove"],["BMY","Bromley North"],
  ["BNA","Barnstaple"],["BNH","Binnegar"],["BNT","Burnham"],
  ["BOG","Bo'ness"],["BON","Bonnybridge"],["BOP","Borough Green"],
  ["BOR","Bordon"],["BOX","Box Hill & Westhumble"],["BPN","Brentwood"],
  ["BPT","Brampton (Cumbria)"],["BRH","Brighton"],["BRI","Bristol Temple Meads"],
  ["BRK","Birkenhead Central"],["BRL","Brockley"],["BRM","Bromborough"],
  ["BRO","Bromsgrove"],["BRS","Bristol Parkway"],["BSK","Bassingbourn"],
  ["BSN","Bishopstone"],["BSS","Bassenthwaite"],
  ["BUG","Burgess Hill"],["BUL","Bullgill"],["BUX","Buxton"],
  ["BWY","Broadway"],["BYF","Byfleet & New Haw"],
  ["CAR","Carlisle"],["CBE","Cambridge"],["CBR","Cambridge North"],
  ["CCH","Chichester"],["CDF","Cardiff Central"],["CDN","Cardiff Queen Street"],
  ["CFN","Cliffe"],["CGA","Clapham"],["CGN","Cogenhoe"],
  ["CHC","Chingford"],["CHD","Chandlers Ford"],["CHE","Chelmsford"],
  ["CHI","Chislehurst"],["CHK","Cheadle Hulme"],["CHL","Cheltenham Spa"],
  ["CHM","Cheam"],["CHN","Cheshunt"],["CHO","Chorleywood"],
  ["CHR","Chertsey"],["CHT","Chatham"],["CHX","London Charing Cross"],
  ["CIL","Clitheroe"],["CIM","Chipping Norton"],
  ["CIT","City Thameslink"],["CKL","Cockfosters"],
  ["CLJ","Clapham Junction"],["CLT","Clacton-on-Sea"],
  ["CMB","Camberwell"],["CMR","Cambridge Road"],
  ["CNM","Cheltenham"],["CNR","Canary Wharf"],["CNW","Carnforth"],
  ["COB","Cobham & Stoke d'Abernon"],["COV","Coventry"],
  ["CRE","Crewe"],["CRS","Crystal Palace"],["CSA","Chessington South"],
  ["CSN","Chessington North"],["CST","London Cannon Street"],
  ["CTK","London City Thameslink"],["CTN","Croydon"],["CTR","Canterbury West"],
  ["CUX","Chingford"],["CWL","Cowal"],["CWU","Cowden"],
  ["DAL","Dalmuir"],["DAN","Danzey"],["DAR","Darlington"],
  ["DAT","Dartford"],["DBY","Derby"],["DCH","Dorchester South"],
  ["DCW","Dorchester West"],["DFD","Deptford"],["DGN","Dingwall"],
  ["DGL","Douglas"],["DGT","Dalgety Bay"],["DID","Didcot Parkway"],
  ["DKG","Docking"],["DLR","Dalmarnock"],["DNC","Doncaster"],
  ["DNG","Dinmore"],["DNR","Dunrobin Castle"],["DON","Doncaster"],
  ["DOR","Dorking"],["DPS","Dorking Deepdene"],["DRF","Driffield"],
  ["DRG","Drigg"],["DRM","Drumchapel"],["DUD","Dudley Port"],
  ["DUR","Durham"],["DWN","Downham Market"],
  ["EAD","East Didsbury"],["EAG","East Grinstead"],["EAR","Earley"],
  ["EBN","Ebbsfleet International"],["ECR","East Croydon"],
  ["EDB","Edinburgh Waverley"],["EFF","Effingham Junction"],
  ["EGH","Egham"],["EGT","East Grinstead"],["ELD","Eldroth"],
  ["ELR","Elgin"],["ELY","Ely"],["EML","East Midlands Parkway"],
  ["ENF","Enfield Chase"],["EPS","Epsom"],["EPW","Epsom Downs"],
  ["ESH","Esher"],["EUS","London Euston"],["EWL","Ewell East"],
  ["EWW","Ewell West"],["EXC","Exeter Central"],["EXD","Exeter St Davids"],
  ["FAV","Faversham"],["FCN","Fenchurch Street"],["FEL","Feltham"],
  ["FER","Ferndown"],["FGT","Folkestone Central"],["FKK","Folkestone West"],
  ["FLD","Fleet"],["FLT","Flitwick"],["FLW","Fallodon"],
  ["FMR","Farnborough (Main)"],["FNR","Farnham"],["FNW","Farnborough North"],
  ["FOK","Folkestone Harbour"],["FPK","Finsbury Park"],["FRB","Fratton"],
  ["FRD","Farncombe"],["FRM","Fairmile"],["FRT","Frant"],
  ["FTN","Farington"],["GBK","Greenbank"],["GCR","Grange Court"],
  ["GCT","Greenwich"],["GFD","Guildford"],["GLC","Glasgow Central"],
  ["GLD","Glasgow Queen Street"],["GLE","Glenrothes"],
  ["GLQ","Glasgow Queen Street"],["GMB","Gomshall"],["GNH","Greenhill"],
  ["GNW","Greenwich"],["GOD","Godalming"],["GOO","Goole"],
  ["GRA","Gravesend"],["GRB","Grays"],["GRI","Grimsby Town"],
  ["GRN","Granton"],["GRS","Gorse Hill"],["GRT","Grantham"],
  ["GSD","Garsdale"],["GTW","Gatwick Airport"],["GUI","Guildford"],
  ["GUN","Gunnersbury"],["GWS","Gillingham (Dorset)"],
  ["HAB","Hamble"],["HAD","Hadley Wood"],["HAG","Hagley"],
  ["HAI","Hale"],["HAJ","Hackney"],["HAL","Halifax"],
  ["HAM","Hampton"],["HAN","Handforth"],["HAO","Hampton Court"],
  ["HAR","Harrow & Wealdstone"],["HAS","Haslemere"],["HAV","Havant"],
  ["HBN","Hebburn"],["HBT","Harbottle"],["HCB","Herne Bay"],
  ["HDE","Huddersfied"],["HEL","Helensburgh Central"],["HFN","Henfaes"],
  ["HGN","Hagley"],["HGS","Highams Park"],["HGT","Highgate"],
  ["HHB","Hitchin"],["HHE","Herne Hill"],["HIG","Highbridge & Burnham"],
  ["HIN","Hinckley"],["HIT","Hitchin"],["HLD","Halewood"],
  ["HLN","Halling"],["HLY","Horley"],["HML","Huddersfield"],
  ["HMN","Hammersmith"],["HMT","Hampton Court"],["HND","Hindon"],
  ["HNH","Henley-in-Arden"],["HNW","Henley-on-Thames"],
  ["HOK","Hook"],["HON","Honiton"],["HOO","Hoo Junction"],
  ["HOR","Horsham"],["HOV","Hove"],["HPA","Horspath"],
  ["HPD","Hampden Park"],["HPE","Hope (Derbyshire)"],
  ["HRM","Hertford North"],["HRN","Horton"],["HRS","Horsforth"],
  ["HRW","Harwich Town"],["HSB","Haslingden"],["HSL","Hessle"],
  ["HST","Hastings"],["HTS","Hatfield"],["HTV","Hertford East"],
  ["HUD","Huddersfield"],["HUL","Hull"],["HUN","Huntingdon"],
  ["HVN","Havant"],["HWB","Harrowby"],["HWD","Horwich Parkway"],
  ["HWW","Horwich"],["HYS","Hayes (Kent)"],
  ["IFD","Ifield"],["IFT","Inverkeithing"],["INV","Inverness"],
  ["IPS","Ipswich"],["ISL","Isleworth"],
  ["KBW","Kew Bridge"],["KCK","Kings Cross"],["KGN","Kingston"],
  ["KGT","Kingston"],["KGX","London King's Cross"],
  ["KLY","Keighley"],["KMK","Kilmarnock"],["KNA","Knottingley"],
  ["KNF","Kensington Olympia"],["KNL","Kenley"],["KSN","Kensington"],
  ["KTN","Kettering"],["KWB","Kew Bridge"],
  ["LAN","Lancaster"],["LAR","Largs"],["LAS","Latchmere"],
  ["LBG","London Bridge"],["LCK","Lockerbie"],["LCN","Luton Airport Pkwy"],
  ["LDS","Leeds"],["LEC","Leagrave"],["LEH","Leigh-on-Sea"],
  ["LEN","Leamington Spa"],["LEO","Leiston"],["LEW","Lewes"],
  ["LGB","Littlehampton"],["LGN","Legbourne Road"],["LGS","Loughborough"],
  ["LHD","Leatherhead"],["LHS","Liss"],["LIG","Liverpool Central"],
  ["LIP","Liphook"],["LIS","Liss"],["LIT","Littlehaven"],
  ["LIV","Liverpool Lime Street"],["LMS","Liverpool South Parkway"],
  ["LNR","Llandrindod"],["LNW","Llandudno Junction"],
  ["LOC","Lockerbie"],["LOM","Loughborough Midland"],
  ["LPH","Liphook"],["LPT","Lipton"],
  ["LRB","Larbert"],["LRC","Lancing"],["LRH","Leigh"],
  ["LST","London Liverpool Street"],["LTN","Luton"],
  ["LUT","Luton Airport Parkway"],
  ["LWS","Lewisham"],["LYD","Lydney"],
  ["MAI","Maidenhead"],["MAN","Manchester Piccadilly"],["MAR","Margate"],
  ["MBK","Millbrook (Hants)"],["MBR","Marylebone"],
  ["MCB","Machynlleth"],["MCV","Manchester Victoria"],
  ["MDB","Middlesbrough"],["MDW","Medway"],["MED","Medstead & Four Marks"],
  ["MEL","Melksham"],["MFD","Maidstone East"],["MFL","Maidstone West"],
  ["MGM","Mulgrave"],["MHM","Mitcham Junction"],["MHS","Mitcham Eastfields"],
  ["MIA","Millom"],["MKC","London Marylebone"],["MKT","Market Harborough"],
  ["MLH","Milngavie"],["MLL","Malling"],["MLS","Mollington"],
  ["MMO","Morpeth"],["MNC","Manchester Oxford Road"],
  ["MNE","Manningtree"],["MNP","Manchester Airport"],
  ["MOR","Moreton (Dorset)"],["MOT","Motspur Park"],
  ["MPL","Meopham"],["MRB","Murthly"],["MRR","Mitre Road"],
  ["MSN","Marston Green"],["MSW","Mousehole"],["MTC","Mitcheldean Road"],
  ["MTG","Montague"],["MTN","Merton Park"],["MYB","London Marylebone"],
  ["NCL","Newcastle"],["NEI","Neils Bridge"],["NEL","New Eltham"],
  ["NEM","New Malden"],["NEP","Newport (South Wales)"],
  ["NET","Netherfield"],["NEW","Newark Castle"],["NFK","Norwich"],
  ["NHE","New Haven"],["NIT","Niton"],["NKG","New Kew Gardens"],
  ["NLN","New Lane"],["NLT","Nailsea & Backwell"],
  ["NMP","Northampton"],["NNT","Nuneaton"],["NOA","North Acton"],
  ["NOR","Norwich"],["NOT","Nottingham"],["NRB","Narberth"],
  ["NRW","Norwich"],["NSB","Norbiton"],["NSG","Norbury"],
  ["NST","Neston"],["NTB","North Berwick"],["NTH","Northwich"],
  ["NTN","Newton-le-Willows"],["NUD","Nundah"],
  ["NWE","Newport (Essex)"],["NWP","Newport"],["NWT","New Cross Gate"],
  ["NXG","New Cross Gate"],["NYM","Nantymoel"],
  ["OKL","Oakleigh Park"],["OKY","Oakley"],["ORE","Ore"],
  ["ORP","Orpington"],["OXF","Oxford"],
  ["PAD","London Paddington"],["PAK","Parkgate"],
  ["PBO","Peterborough"],["PDW","Paddock Wood"],
  ["PET","Peterborough"],["PHG","Porthkerry"],
  ["PKG","Parkway (Bristol)"],["PKS","Polkemmet"],
  ["PLD","Plymstock"],["PLC","Plymouth"],["PLU","Plumstead"],
  ["PMH","Portsmouth & Southsea"],["PMP","Portsmouth Harbour"],
  ["PNE","Pinhoe"],["PNL","Peñarlag"],["PNR","Penrith"],
  ["PNS","Penistone"],["PNW","Penwortham"],
  ["POK","Pokesdown"],["POO","Poole"],["POT","Potters Bar"],
  ["PPL","Papplewick"],["PPM","Papplethorpe"],
  ["PRL","Penarth"],["PRS","Prestonpans"],["PRT","Preston"],
  ["PUL","Pulborough"],["PYC","Paignton"],["PYG","Paignton"],
  ["QBR","Queen's Road (Peckham)"],["QPK","Queens Park (Glasgow)"],
  ["QPW","Queens Park (London)"],["QRP","Quarry Road"],
  ["RAI","Rainham (Essex)"],["RAN","Randalstown"],["RAU","Rawcliffe"],
  ["RDB","Redbridge"],["RDD","Redditch"],["RDE","Redhill"],
  ["RDG","Reading"],["REI","Reigate"],["RGT","Reigate"],
  ["RHD","Redhill"],["RIC","Richmond"],["RIG","Rigg"],
  ["ROE","Roe Green"],["ROM","Romsey"],["ROY","Roy Bridge"],
  ["RRB","Redbridge"],["RSG","Ramsgate"],["RUG","Rugby"],
  ["RYD","Ryde"],["RYE","Rye"],
  ["SAL","Salisbury"],["SAW","Sawbridgeworth"],["SBY","Shrewsbury"],
  ["SCG","Scarborough"],["SCN","Sherborne"],["SDG","Sandgate"],
  ["SDS","Sands"],["SEA","Seaham"],["SED","Sedgefield"],
  ["SEF","Sefton Park"],["SEN","Sennen"],["SEV","Sevenoaks"],
  ["SEW","Sevenoaks"],["SFD","Sheffield"],["SGL","Shoreham-by-Sea"],
  ["SGN","Shepperton"],["SHF","Sheffield"],["SHL","Southall"],
  ["SHN","Shoreham (Kent)"],["SHO","Shoeburyness"],
  ["SHP","Shepreth"],["SHR","Shrewsbury"],["SHS","Shirley"],
  ["SHW","Southwick"],["SIL","Sileby"],["SIT","Sittingbourne"],
  ["SKG","Stockport"],["SKI","Skipton"],["SKN","Stoke-on-Trent"],
  ["SKW","Skegness"],["SLA","Slade Green"],["SLO","Slough"],
  ["SMC","St Margarets (Herts)"],["SML","Smallheath"],
  ["SMR","Stamford"],["SMT","Seaton (Devon)"],["SNA","Snaith"],
  ["SNF","Sandford & Banwell"],["SNN","Sannon"],["SNO","Snodland"],
  ["SNR","Stainer"],["SOA","Southend Airport"],["SOB","Soberton"],
  ["SOC","Southampton Central"],["SOF","Southend-on-Sea"],
  ["SOL","Solihull"],["SON","Sonning"],["SOU","Southampton"],
  ["SOV","Southampton Airport Pkwy"],["SPC","St Pancras International"],
  ["SPG","Staplehurst"],["SPT","Stockport"],["SRH","Streatham"],
  ["SRS","Streatham Common"],["SRW","Streatham Hill"],
  ["SSC","Slade Green"],["SSS","Saltash"],["STA","Staines"],
  ["STG","Stirling"],["STH","Stratford (London)"],
  ["STJ","St Johns (Kent)"],["STK","Stoke-on-Trent"],
  ["STL","Strawberry Hill"],["STN","Stoneleigh"],
  ["STP","London St Pancras Intl"],["STS","Stroud"],
  ["STW","Stonebridge Park"],["SUI","Surbiton"],["SUN","Sunningdale"],
  ["SUR","Surbiton"],["SUT","Sutton (Surrey)"],
  ["SVB","Silverdale"],["SVG","Stevenage"],["SWI","Swindon"],
  ["SWK","Stockwell"],["SWL","Sewell"],["SWM","Swanscombe"],
  ["SWN","Swanley"],["SWR","Stour"],["SWT","Swanley"],
  ["SYL","Syon Lane"],["SYS","Syston"],
  ["TAD","Tadworth"],["TBW","Tonbridge"],["TDB","Todbridge"],
  ["TDD","Teddington"],["TDU","Templecombe"],
  ["TEA","Teignmouth"],["TED","Teddington"],
  ["TET","Thetford"],["THS","Thames Ditton"],
  ["TIP","Tipton"],["TIS","Tisbury"],["TLH","Tallington"],
  ["TMB","Tamworth"],["TMP","Templecombe"],["TMS","Tameside"],
  ["TNB","Tonbridge"],["TND","Tyndrum Lower"],
  ["TNN","Taunton"],["TON","Tonbridge"],["TPB","Topsham"],
  ["TRE","Trentham"],["TRL","Trowbridge"],["TRN","Tring"],
  ["TRO","Trowell"],["TRS","Treherbert"],["TRU","Truro"],
  ["TSN","Tiverton Parkway"],["TTC","Tattenham Corner"],
  ["TTE","Tottington"],["TTF","Totton"],["TTH","Tottenham Hale"],
  ["TTN","Totten"],["TWI","Twickenham"],["TWW","Thatcham"],
  ["URM","Urmston"],
  ["VIC","London Victoria"],["VIR","Virginia Water"],["VXH","Vauxhall"],
  ["WAL","Walton-on-Thames"],["WAT","London Waterloo"],
  ["WBQ","West Byfleet"],["WBY","West Byfleet"],
  ["WCB","Westcliff"],["WCK","Wick"],["WCL","Waltham Cross"],
  ["WCR","Worcester Park"],["WCX","Worcester"],
  ["WDB","Windermere"],["WDD","Woodside"],["WDE","Woodmansterne"],
  ["WDN","Widdrington"],["WEH","Weymouth"],
  ["WEL","Wellingborough"],["WEM","Wembley Central"],
  ["WEY","Weybridge"],["WFH","Welford"],["WFJ","Welford & Kilworth"],
  ["WGC","Welwyn Garden City"],["WHI","Whitchurch (Hants)"],
  ["WHL","Whalley"],["WHM","Wareham"],
  ["WIM","Wimbledon"],["WIN","Winchester"],["WIT","Witley"],
  ["WKF","Wakefield Westgate"],["WKG","Woking"],
  ["WLD","Willsden"],["WLF","Willsden Green"],
  ["WLL","Wallasey"],["WLN","Wallington"],["WLO","Waterloo"],
  ["WLT","Walthamstow Central"],["WLW","Walthamstow Queens Road"],
  ["WMB","Wembley Stadium"],["WMD","Wimbledon"],["WMG","Wemyss Bay"],
  ["WML","Watermills"],["WMS","Wylam"],["WMT","Westbury"],
  ["WNA","Wigan North Western"],["WNG","Wigan Wallgate"],
  ["WNH","Wrington"],["WNW","Winnersh"],["WOK","Woking"],
  ["WOL","Wolverhampton"],["WOO","Wool"],["WOR","Worcester Shrub Hill"],
  ["WPL","West Byfleet"],["WRP","Worplesdon"],
  ["WSR","Worcester"],["WST","Westbury"],
  ["WTB","Whitstable"],["WTH","Worthing"],["WTO","Walton-on-Thames"],
  ["WTT","Wotton"],["WWH","Whitehaven"],["WYB","Weybridge"],
  ["YAL","Yalding"],["YEO","Yeovil Junction"],["YEV","Yeovil Pen Mill"],
  ["YNW","Ynysybwl"],["YOK","Yoker"],["YRK","York"],["YRM","Yarmouth"],
  ["YVJ","Yeovil Junction"],
];

class TrainTrackerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._narrow = false;
    this._state = null;
    this._loading = true;
    this._refreshing = false;
    this._error = null;
    this._selectedEntryId = window.localStorage.getItem("train_tracker_entry_id") || null;
    this._direction = new Date().getHours() < 13 ? "outbound" : "homebound";
    this._settingsOpen = false;
    this._settingsPayload = null;
    this._savingSettings = false;
    this._delayRepayEntries = [];
    this._expandedClaimId = null;
    this._copiedField = null;
    this._pollTimer = null;
    // Live Trains tab state
    this._liveMode = false;
    this._liveFrom = "";
    this._liveTo = "";
    this._liveResults = null;
    this._liveLoading = false;
    this._liveError = null;
  }

  set hass(hass) {
    const firstLoad = !this._hass;
    this._hass = hass;
    if (firstLoad) {
      this._fetchState();
      this._startPolling();
    }
  }

  set narrow(value) {
    this._narrow = Boolean(value);
    this._render();
  }

  connectedCallback() {
    // Belt-and-suspenders: stop keyboard events escaping shadow DOM while an lt-input is focused,
    // catching any HA global shortcut listeners that run before our per-element handlers.
    this.addEventListener("keydown", (e) => {
      if (this.shadowRoot?.activeElement?.classList.contains("lt-input")) {
        e.stopPropagation();
      }
    }, { capture: true });
  }

  disconnectedCallback() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
  }

  _startPolling() {
    if (this._pollTimer) clearInterval(this._pollTimer);
    this._pollTimer = setInterval(() => {
      if (!this._settingsOpen) this._fetchState(true);
    }, 30000);
  }

  async _openSettings() {
    if (!this._hass) return;
    try {
      const msg = { type: "train_tracker/get_user_settings" };
      if (this._selectedEntryId) msg.entry_id = this._selectedEntryId;
      this._settingsPayload = await this._hass.callWS(msg);
      this._settingsOpen = true;
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Unable to load profile settings.";
    }
    this._render();
  }

  async _saveSettings(formEl) {
    if (!this._hass || !this._settingsPayload) return;
    const fd = new FormData(formEl);
    const settings = {
      commuter_name: fd.get("commuter_name"),
      tracker_entity: fd.get("tracker_entity"),
      commuter_notify_service: fd.get("commuter_notify_service"),
      partner_notify_service: fd.get("partner_notify_service"),
      home_station: fd.get("home_station"),
      work_station: fd.get("work_station"),
      primary_via: fd.get("primary_via"),
      fallback_via: fd.get("fallback_via"),
      approach_radius_m: Number(fd.get("approach_radius_m")),
      response_timeout_min: Number(fd.get("response_timeout_min")),
      min_change_sec: Number(fd.get("min_change_sec")),
      door_close_sec: Number(fd.get("door_close_sec")),
      delay_alert_min: Number(fd.get("delay_alert_min")),
      short_form_coaches: Number(fd.get("short_form_coaches")),
      morning_start_hour: Number(fd.get("morning_start_hour")),
      morning_end_hour: Number(fd.get("morning_end_hour")),
      evening_start_hour: Number(fd.get("evening_start_hour")),
      evening_end_hour: Number(fd.get("evening_end_hour")),
    };

    this._savingSettings = true;
    this._render();
    try {
      this._state = await this._hass.callWS({
        type: "train_tracker/save_user_settings",
        entry_id: this._settingsPayload.entry_id,
        settings,
      });
      this._settingsOpen = false;
      this._settingsPayload = null;
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Failed to save profile settings.";
    } finally {
      this._savingSettings = false;
      this._render();
    }
  }

  async _fetchState(silent = false) {
    if (!this._hass) return;
    if (!silent) {
      this._loading = true;
      this._render();
    }
    try {
      const msg = { type: "train_tracker/state" };
      if (this._selectedEntryId) msg.entry_id = this._selectedEntryId;
      this._state = await this._hass.callWS(msg);
      // Only adopt server's entry_id on first load; never let a stale response
      // overwrite an explicit tab selection the user has already made.
      if (!this._selectedEntryId && this._state?.selected_entry_id) {
        this._selectedEntryId = this._state.selected_entry_id;
      }
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Unable to load Train Tracker state.";
    } finally {
      this._loading = false;
      this._render();
    }
    // Load delay repay log in background (non-blocking)
    this._fetchDelayRepay();
  }

  async _fetchDelayRepay() {
    if (!this._hass) return;
    try {
      const msg = { type: "train_tracker/delay_repay_log" };
      const result = await this._hass.callWS(msg);
      this._delayRepayEntries = result?.entries || [];
      // Update only the delay repay section in-place to avoid a full re-render
      // race with the already-wired main DOM.
      const section = this.shadowRoot?.querySelector(".dr-section-host");
      if (section) {
        try {
          section.innerHTML = this._renderDelayRepay();
          this._wireDelayRepay();
        } catch (e) {
          console.error("[TrainTracker] delay repay render error:", e);
        }
      } else {
        // Section not in DOM yet — fall back to full render.
        this._render();
      }
    } catch (err) {
      console.error("[TrainTracker] delay_repay_log fetch failed:", err);
    }
  }

  _toggleClaimExpand(entryId) {
    this._expandedClaimId = this._expandedClaimId === entryId ? null : entryId;
    this._copiedField = null;
    this._updateDelayRepaySection();
  }

  async _copyField(fieldKey, value) {
    try {
      await navigator.clipboard.writeText(value);
      this._copiedField = fieldKey;
      this._updateDelayRepaySection();
      setTimeout(() => {
        this._copiedField = null;
        this._updateDelayRepaySection();
      }, 1800);
    } catch (_) {}
  }

  async _toggleDelayRepayClaimed(delayId, currentlyClaimed) {
    if (!this._hass) return;
    try {
      const result = await this._hass.callWS({
        type: "train_tracker/delay_repay_mark_claimed",
        delay_id: delayId,
        claimed: !currentlyClaimed,
      });
      this._delayRepayEntries = result?.entries || [];
      this._updateDelayRepaySection();
    } catch (_) {
      // non-critical
    }
  }

  async _callAction(type, payload = {}) {
    if (!this._hass) return;
    this._refreshing = true;
    this._render();
    try {
      const msg = { type, ...payload };
      if (this._selectedEntryId) msg.entry_id = this._selectedEntryId;
      this._state = await this._hass.callWS(msg);
      this._error = null;
    } catch (err) {
      this._error = err?.message || "Action failed.";
    } finally {
      this._refreshing = false;
      this._render();
    }
  }

  _renderCommuterSwitcher() {
    const commuters = this._state?.commuters || [];
    const pills = commuters
      .map((c) => {
        const active = !this._liveMode && c.entry_id === this._selectedEntryId;
        const trackingDot =
          c.status === "tracking" ? `<span class="live-dot" title="Tracking active"></span>` : "";
        return `
          <button
            class="commuter-pill ${active ? "active" : ""}"
            data-entry-id="${this._escape(c.entry_id)}"
          >
            ${trackingDot}
            <span>${this._escape(c.commuter_name)}</span>
            <span class="pill-route">${this._escape(c.home_station)} ↔ ${this._escape(
          c.work_station
        )}</span>
          </button>
        `;
      })
      .join("");
    const liveBtn = `
      <button class="commuter-pill ${this._liveMode ? "active" : ""}" data-live-trains="1">
        <span>🔍 Live Trains</span>
      </button>
    `;
    return `<div class="commuter-bar">${pills}${liveBtn}</div>`;
  }

  _formatMargin(sec) {
    if (sec === null || sec === undefined) return "";
    const sign = sec < 0 ? "-" : "";
    const abs = Math.abs(sec);
    const m = Math.floor(abs / 60);
    const s = abs % 60;
    return s ? `${sign}${m}m ${s}s` : `${sign}${m}m`;
  }

  _connBadge(status, marginSec, isUnofficial) {
    if (status === "direct") {
      return `<span class="badge badge-direct">Direct</span>`;
    }
    const marginText = this._formatMargin(marginSec);
    const uno = isUnofficial ? " • Unofficial" : "";
    if (status === "comfortable") {
      return `<span class="badge badge-ok">Change ${marginText}</span>`;
    }
    if (status === "tight") {
      return `<span class="badge badge-warn">Tight ${marginText}${uno}</span>`;
    }
    if (status === "at_risk") {
      return `<span class="badge badge-danger">At Risk ${marginText}</span>`;
    }
    return `<span class="badge badge-muted">No connection</span>`;
  }

  _escape(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  _coachPill(coaches) {
    if (!coaches || coaches <= 0) return "";
    const shortMax = this._state?.config?.short_form_coaches ?? 5;
    if (coaches <= shortMax) {
      return `<span class="badge badge-danger">${this._escape(coaches)} coaches • Short</span>`;
    }
    return `<span class="badge badge-muted">${this._escape(coaches)} coaches</span>`;
  }

  _renderActiveJourney(journey) {
    if (!journey || (journey.status !== "tracking" && journey.status !== "arrived")) {
      return "";
    }
    const svc = journey.active_service;
    const conn = journey.connecting_service;
    const isArrived = journey.status === "arrived";
    const lockBadge =
      journey.lock_mode === "gps_guessed"
        ? `<span class="badge badge-warn">GPS Auto-Match</span>`
        : `<span class="badge badge-ok">Confirmed</span>`;

    const delayBadge =
      journey.delay_minutes > 0
        ? `<span class="badge badge-danger">+${journey.delay_minutes}m late</span>`
        : `<span class="badge badge-ok">On time</span>`;

    const lastLateSec = journey.last_passed_lateness_sec;
    const lastLateText = journey.last_passed_lateness_text || "";
    const lastPassedTime = journey.last_passed_stop_time || "";
    const lastSubParts = [lastPassedTime, lastLateText].filter(Boolean);
    const lastSubCls =
      lastLateSec == null
        ? ""
        : lastLateSec >= 60
        ? "status-warn"
        : "status-ok";

    const allCps = svc?.calling_points || [];
    const boardIdx = svc?.board_crs
      ? allCps.findIndex((cp) => cp.crs === svc.board_crs)
      : -1;
    const startIdx = boardIdx > 2 ? boardIdx - 2 : 0;
    const alightCrs = conn
      ? journey.active_option?.interchange_crs
      : journey.destination_crs;
    const alightIdx = alightCrs
      ? allCps.findIndex((cp, i) => i >= Math.max(0, boardIdx) && cp.crs === alightCrs)
      : -1;
    const endIdx =
      alightIdx >= 0 && alightIdx + 3 < allCps.length ? alightIdx + 3 : allCps.length;
    const visibleCps = allCps.slice(startIdx, endIdx);
    const hiddenBefore = startIdx;
    const hiddenAfter = allCps.length - endIdx;

    const beforeRow =
      hiddenBefore > 0
        ? `<div class="cp-row cp-passed"><span class="cp-name">… ${hiddenBefore} earlier stops from ${this._escape(
            svc?.origin_name || ""
          )}</span></div>`
        : "";
    const afterRow =
      hiddenAfter > 0
        ? `<div class="cp-row cp-passed"><span class="cp-name">… continues to ${this._escape(
            svc?.destination_name || ""
          )}</span></div>`
        : "";

    const callingPoints =
      beforeRow +
      visibleCps
        .map((cp) => {
          const cls = cp.is_cancelled
            ? "cp-cancelled"
            : cp.has_passed
            ? "cp-passed"
            : cp.crs === journey.next_stop_crs
            ? "cp-next"
            : "cp-upcoming";
          const timeStr = cp.at || cp.et || cp.st || "";
          return `
          <div class="cp-row ${cls}">
            <span class="cp-dot"></span>
            <span class="cp-name">${this._escape(cp.location_name)}</span>
            <span class="cp-time">${this._escape(timeStr)}</span>
          </div>
        `;
        })
        .join("") +
      afterRow;

    const connBlock = conn
      ? `
        <div class="conn-box ${journey.connection_status}">
          <div>
            <strong>Connecting Leg 2:</strong>
            ${this._escape(conn.std)} ${this._escape(conn.board_crs)} → ${this._escape(
          journey.destination_crs
        )}
            ${conn.platform ? `<span class="plat-pill">Plat ${this._escape(conn.platform)}</span>` : ""}
            ${this._coachPill(conn.coaches)}
          </div>
          <div>${this._connBadge(
            journey.connection_status,
            journey.connection_margin_sec,
            false
          )}</div>
        </div>
      `
      : "";

    return `
      <section class="card active-card">
        <div class="card-header">
          <div>
            <div class="eyebrow">${isArrived ? "JOURNEY ARRIVED" : "ACTIVE JOURNEY"}</div>
            <h2>
              ${this._escape(svc?.std || "")} to ${this._escape(svc?.destination_name || "")}
              ${
                svc?.platform
                  ? `<span class="plat-pill">Plat ${this._escape(svc.platform)}</span>`
                  : ""
              }
              ${this._coachPill(svc?.coaches)}
            </h2>
          </div>
          <div class="badges">
            ${lockBadge}
            ${delayBadge}
          </div>
        </div>

        <div class="kpi-grid">
          <div class="kpi">
            <span class="kpi-label">ETA ${this._escape(journey.destination_crs)}</span>
            <span class="kpi-value">${this._escape(journey.eta_destination || "TBC")}</span>
          </div>
          <div class="kpi">
            <span class="kpi-label">${
              journey.next_stop_at_platform ? "At Platform" : "Next Stop"
            }</span>
            <span class="kpi-value">${this._escape(journey.next_stop_name || "—")}</span>
            <span class="kpi-sub">${this._escape(
              journey.next_stop_at_platform && journey.next_stop_eta
                ? `Dep ${journey.next_stop_eta}`
                : journey.next_stop_eta || ""
            )}</span>
          </div>
          <div class="kpi">
            <span class="kpi-label">Last Passed</span>
            <span class="kpi-value">${this._escape(journey.last_passed_stop_name || "Not departed")}</span>
            ${
              lastSubParts.length
                ? `<span class="kpi-sub ${lastSubCls}">${this._escape(lastSubParts.join(" • "))}</span>`
                : ""
            }
          </div>
        </div>

        ${
          journey.delay_reason
            ? `<div class="alert-banner alert-warn">${this._escape(journey.delay_reason)}</div>`
            : ""
        }

        ${connBlock}

        ${callingPoints ? `<div class="timeline">${callingPoints}</div>` : ""}

        <div class="action-row">
          ${
            journey.direction === "homebound"
              ? `<button class="btn btn-secondary" data-action="send_update">Send Update to Jo</button>`
              : ""
          }
          ${
            conn
              ? `<button class="btn btn-secondary" data-action="stop_interchange">Stop at ${this._escape(
                  journey.active_option?.interchange_crs || "Interchange"
                )}</button>`
              : ""
          }
          <button class="btn btn-danger" data-action="cancel">End Journey</button>
        </div>
      </section>
    `;
  }

  _renderOptions(rec, activeJourney) {
    if (!rec) {
      return `<div class="card empty">No live departure data yet. Tap Refresh to query Darwin.</div>`;
    }

    const bannerClass = rec.primary_disrupted ? "alert-danger" : "alert-info";
    const activeOptId = activeJourney?.active_option?.option_id;

    const cards = (rec.options || [])
      .map((opt) => {
        const leg1 = opt.leg1;
        const leg2 = opt.leg2;
        const isLocked = activeJourney?.status === "tracking" && activeOptId === opt.option_id;
        const plat1 = leg1.platform ? `Plat ${leg1.platform}` : "Plat TBC";
        const statusCls =
          leg1.status_text === "On time"
            ? "status-ok"
            : leg1.status_text === "Cancelled"
            ? "status-bad"
            : "status-warn";

        const leg2Line = leg2
          ? `
            <div class="leg2-row">
              <span>
                Change at <strong>${this._escape(opt.interchange_crs)}</strong>
                (arr ${this._escape(opt.interchange_arrival || "?")}) →
                <strong>${this._escape(leg2.effective_departure || leg2.std)}</strong>
                ${leg2.platform ? `<span class="plat-pill small">Plat ${this._escape(leg2.platform)}</span>` : ""}
              </span>
              ${this._connBadge(
                opt.connection_status,
                opt.connection_margin_sec,
                opt.is_unofficial_connection
              )}
            </div>
          `
          : `
            <div class="leg2-row">
              <span>${this._escape(opt.notes || "Direct service")}</span>
              ${this._connBadge(opt.connection_status, null, false)}
            </div>
          `;

        return `
          <div class="option-card ${isLocked ? "option-locked" : ""} ${
          !opt.is_viable ? "option-dim" : ""
        }">
            <div class="option-top">
              <div class="dep-block">
                <span class="dep-time">${this._escape(leg1.std || "?")}</span>
                <span class="dep-status ${statusCls}">${this._escape(leg1.status_text)}</span>
              </div>

              <div class="route-block">
                <div class="route-title">
                  <strong>${this._escape(opt.route_label)}</strong>
                  <span class="plat-pill">${this._escape(plat1)}</span>
                </div>
                <div class="route-sub">
                  To ${this._escape(leg1.destination_name)}
                  ${
                    opt.total_duration_min != null
                      ? ` • ${opt.total_duration_min} min`
                      : ""
                  }
                </div>
              </div>

              <div class="arr-block">
                <span class="arr-label">Arr ${this._escape(opt.destination_crs)}</span>
                <span class="arr-time">${this._escape(
                  opt.destination_arrival || opt.interchange_arrival || "—"
                )}</span>
              </div>
            </div>

            ${leg2Line}

            ${
              opt.notes && leg2
                ? `<div class="option-note">${this._escape(opt.notes)}</div>`
                : ""
            }
            ${
              leg1.delay_reason
                ? `<div class="option-note warn">${this._escape(leg1.delay_reason)}</div>`
                : ""
            }

            <div class="option-footer">
              <button
                class="btn ${isLocked ? "btn-secondary" : "btn-primary"}"
                data-select-option="${this._escape(opt.option_id)}"
                ${isLocked ? "disabled" : ""}
              >
                ${
                  isLocked
                    ? "Tracking this train"
                    : leg1.platform
                    ? "I'm on this train"
                    : "Track & Alert Platform"
                }
              </button>
            </div>
          </div>
        `;
      })
      .join("");

    return `
      <div class="alert-banner ${bannerClass}">
        <strong>${this._escape(rec.headline)}</strong>
        ${
          rec.disruption_summary
            ? `<div class="disruption-detail">${this._escape(rec.disruption_summary)}</div>`
            : ""
        }
      </div>
      <div class="options-list">
        ${cards || `<div class="card empty">No matching services in the next 2 hours.</div>`}
      </div>
    `;
  }

  _renderLog(journey) {
    const entries = journey?.notification_log || [];
    if (!entries.length) return "";
    const rows = [...entries]
      .reverse()
      .slice(0, 8)
      .map(
        (e) => `
        <div class="log-row">
          <span class="log-time">${this._escape(e.time)}</span>
          <span class="badge ${e.recipient === "partner" ? "badge-direct" : "badge-muted"}">
            ${e.recipient === "partner" ? "Jo" : "Ben"}
          </span>
          <span class="log-msg">${this._escape(e.message)}</span>
        </div>
      `
      )
      .join("");

    return `
      <section class="card">
        <h3>Recent Notifications</h3>
        <div class="log-list">${rows}</div>
      </section>
    `;
  }

  async _searchLiveTrains(fromCrs, toCrs) {
    if (!fromCrs) return;
    this._liveLoading = true;
    this._liveError = null;
    this._liveResults = null;
    this._render();
    try {
      const msg = { type: "train_tracker/live_departures", from_crs: fromCrs };
      if (toCrs) msg.to_crs = toCrs;
      const result = await this._hass.callWS(msg);
      this._liveResults = result;
    } catch (err) {
      this._liveError = err?.message || "Failed to fetch departures.";
    } finally {
      this._liveLoading = false;
      this._render();
    }
  }

  _renderLiveTrains() {
    const stationMatch = (q) => {
      const u = q.trim().toUpperCase();
      if (!u) return [];
      // Exact CRS match first
      const exact = LIVE_STATIONS.filter(([crs]) => crs === u);
      if (exact.length) return exact;
      // Name / partial CRS match
      return LIVE_STATIONS.filter(
        ([crs, name]) => crs.startsWith(u) || name.toUpperCase().includes(u)
      ).slice(0, 8);
    };

    const fromSuggestions = this._liveFrom.length >= 2 ? stationMatch(this._liveFrom) : [];
    const toSuggestions   = this._liveTo.length >= 2   ? stationMatch(this._liveTo)   : [];

    const suggestList = (id, items) =>
      `<ul class="lt-suggest" id="${id}" ${items.length ? "" : "hidden"}>${items
        .map(([crs, name]) => `<li class="lt-suggest-item" data-crs="${crs}" data-list="${id}">${name} <span class="lt-crs">${crs}</span></li>`)
        .join("")}</ul>`;

    const servicesHtml = this._liveResults
      ? this._renderLiveResults(this._liveResults)
      : "";

    return `
      <section class="card lt-card">
        <h3 class="lt-heading">Live Departures</h3>
        <div class="lt-form">
          <div class="lt-field-wrap">
            <div class="lt-field">
              <label class="lt-label">From</label>
              <input
                class="lt-input"
                id="lt-from"
                type="text"
                placeholder="Station name or CRS (e.g. WYB)"
                value="${this._escape(this._liveFrom)}"
                autocomplete="off"
              />
              ${suggestList("lt-from-list", fromSuggestions)}
            </div>
            <div class="lt-field">
              <label class="lt-label">To <span class="lt-optional">(optional)</span></label>
              <input
                class="lt-input"
                id="lt-to"
                type="text"
                placeholder="Filter by destination"
                value="${this._escape(this._liveTo)}"
                autocomplete="off"
              />
              ${suggestList("lt-to-list", toSuggestions)}
            </div>
          </div>
          <button class="btn btn-primary lt-search-btn" id="lt-search" ${this._liveLoading ? "disabled" : ""}>
            ${this._liveLoading ? "Searching…" : "Search"}
          </button>
        </div>
        ${this._liveError ? `<div class="alert-banner alert-danger">${this._escape(this._liveError)}</div>` : ""}
        ${servicesHtml}
      </section>
    `;
  }

  _renderLiveResults(data) {
    const services = data.services || [];
    const fromCrs = data.from_crs || "";
    const toCrs = data.to_crs || "";

    const title = toCrs
      ? `${fromCrs} → ${toCrs}`
      : `Departures from ${fromCrs}`;

    if (!services.length) {
      return `<p class="empty">No departures found.</p>`;
    }

    const rows = services.map((svc) => {
      const isCancelled = svc.is_cancelled || svc.status === "Cancelled";
      const statusClass = isCancelled
        ? "status-danger"
        : svc.status === "On time"
        ? "status-ok"
        : "status-warn";

      const platform = svc.platform ? `<span class="lt-platform">Plat ${this._escape(svc.platform)}</span>` : "";
      const coaches = svc.coaches ? `<span class="lt-coaches">${svc.coaches} coaches</span>` : "";

      const cps = (svc.calling_points || []).slice(1); // skip origin
      const cpStr = cps.length
        ? cps.map((cp) => {
            const t = cp.etd && cp.etd !== "On time" ? cp.etd : cp.std;
            return `${this._escape(cp.name)}${t ? " " + t : ""}`;
          }).join(" · ")
        : "";

      const reason = svc.delay_reason || svc.cancel_reason
        ? `<div class="lt-reason">${this._escape(svc.delay_reason || svc.cancel_reason)}</div>`
        : "";

      return `
        <div class="lt-row ${isCancelled ? "lt-cancelled" : ""}">
          <div class="lt-row-head">
            <span class="lt-time">${this._escape(svc.std || "")}</span>
            <span class="lt-dest">${this._escape(svc.destination)}</span>
            <span class="lt-status ${statusClass}">${this._escape(svc.status)}</span>
            ${platform}
            ${coaches}
          </div>
          ${cpStr ? `<div class="lt-cps">${cpStr}</div>` : ""}
          ${reason}
        </div>
      `;
    }).join("");

    return `
      <div class="lt-results">
        <div class="lt-results-title">${this._escape(title)}</div>
        ${rows}
      </div>
    `;
  }

  _renderDelayRepay() {
    const entries = this._delayRepayEntries;
    if (!entries) return "";

    const rows = entries
      .slice(0, 50)
      .map((e, i) => {
        const claimed = Boolean(e.claimed);
        const dateStr = e.date
          ? new Date(e.date + "T12:00:00").toLocaleDateString("en-GB", {
              weekday: "short",
              day: "numeric",
              month: "short",
              year: "numeric",
            })
          : "";
        const dirLabel = e.direction === "outbound" ? "→ Work" : "→ Home";
        const route = this._escape(e.route_label || "Direct");
        const planned =
          e.planned_departure && e.planned_arrival
            ? `${this._escape(e.planned_departure)} → ${this._escape(e.planned_arrival)}`
            : e.planned_departure
            ? `Dep ${this._escape(e.planned_departure)}`
            : "";
        const actual = e.actual_arrival ? `Arr ${this._escape(e.actual_arrival)}` : "";
        const delay = `+${e.delay_minutes} min`;
        return `
          <div class="dr-row ${claimed ? "dr-claimed" : ""}">
            <div class="dr-left">
              <span class="dr-date">${this._escape(dateStr)}</span>
              <span class="dr-route">${dirLabel} · ${route}</span>
              ${planned ? `<span class="dr-times">${planned}${actual ? ` · actual ${actual}` : ""}</span>` : ""}
            </div>
            <div class="dr-right">
              <span class="dr-delay ${claimed ? "" : "status-warn"}">${delay} late</span>
              ${
                !claimed
                  ? `<button class="btn btn-primary dr-claim-btn" data-claim-entry-idx="${i}">
                      ${this._expandedClaimId === e.id ? "Hide ▲" : "Claim →"}
                    </button>`
                  : ""
              }
              <label class="dr-claim-label" title="${claimed ? "Claimed — click to unmark" : "Mark as claimed"}">
                <input
                  type="checkbox"
                  class="dr-claim-cb"
                  data-delay-id="${this._escape(e.id)}"
                  data-claimed="${claimed ? "1" : "0"}"
                  ${claimed ? "checked" : ""}
                />
                ${claimed ? "Claimed ✓" : "Filed? ☐"}
              </label>
            </div>
          </div>
          ${this._expandedClaimId === e.id ? this._renderClaimCard(e) : ""}
        `;
      })
      .join("");

    const unclaimed = entries.filter((e) => !e.claimed).length;
    const badge =
      unclaimed > 0
        ? `<span class="dr-badge">${unclaimed} unclaimed</span>`
        : `<span class="dr-badge dr-badge-ok">All claimed</span>`;

    return `
      <section class="card">
        <div class="dr-header">
          <h3>Delay Repay Log</h3>
          ${badge}
        </div>
        ${
          entries.length === 0
            ? `<p class="empty">No eligible delays recorded yet (≥15 min threshold).</p>`
            : `<div class="dr-list">${rows}</div>`
        }
      </section>
    `;
  }

  _renderClaimCard(e) {
    const d = e.date ? new Date(e.date + "T12:00:00") : null;
    const dateStr = d
      ? d.toLocaleDateString("en-GB", {
          weekday: "long",
          day: "numeric",
          month: "long",
          year: "numeric",
        })
      : "";
    const origin = e.origin_name || e.origin_crs || "";
    const dest   = e.destination_name || e.destination_crs || "";

    const fields = [
      { key: "date",      label: "Date",              value: dateStr },
      { key: "origin",    label: "From",              value: origin },
      { key: "dest",      label: "To",                value: dest },
      { key: "dep",       label: "Planned departure", value: e.planned_departure || "" },
      { key: "arr_plan",  label: "Planned arrival",   value: e.planned_arrival || "" },
      { key: "arr_act",   label: "Actual arrival",    value: e.actual_arrival || "" },
      { key: "delay",     label: "Delay (minutes)",   value: String(e.delay_minutes) },
    ].filter((f) => f.value);

    const rows = fields
      .map((f) => {
        const copied = this._copiedField === `${e.id}:${f.key}`;
        return `
          <div class="cc-row">
            <span class="cc-label">${f.label}</span>
            <span class="cc-value">${this._escape(f.value)}</span>
            <button
              class="cc-copy ${copied ? "cc-copied" : ""}"
              data-copy-id="${this._escape(e.id)}"
              data-copy-key="${f.key}"
              data-copy-val="${this._escape(f.value)}"
              title="Copy ${f.label}"
            >${copied ? "✓" : "Copy"}</button>
          </div>`;
      })
      .join("");

    return `
      <div class="claim-card">
        <div class="claim-card-head">
          <span>Claim reference details</span>
          <a href="https://delayrepay.southwesternrailway.com/" target="_blank" rel="noopener" class="btn btn-primary cc-portal-btn">
            Open SWR Portal ↗
          </a>
        </div>
        <div class="cc-fields">${rows}</div>
      </div>
    `;
  }

  _renderSelectOptions(options, currentVal) {
    const list = [...(options || [])];
    if (currentVal && !list.some((o) => o.value === currentVal)) {
      list.splice(1, 0, { value: currentVal, label: currentVal });
    }
    return list
      .map(
        (o) =>
          `<option value="${this._escape(o.value)}" ${
            o.value === currentVal ? "selected" : ""
          }>${this._escape(o.label)}</option>`
      )
      .join("");
  }

  _renderSettingsModal() {
    if (!this._settingsOpen || !this._settingsPayload) return "";
    const s = this._settingsPayload.settings || {};
    const trackerOpts = this._renderSelectOptions(
      this._settingsPayload.tracker_options,
      s.tracker_entity || ""
    );
    const commuterNotifyOpts = this._renderSelectOptions(
      this._settingsPayload.notify_options,
      s.commuter_notify_service || ""
    );
    const partnerNotifyOpts = this._renderSelectOptions(
      this._settingsPayload.notify_options,
      s.partner_notify_service || ""
    );

    return `
      <div class="modal-backdrop" data-close-backdrop="1">
        <div class="modal-card">
          <div class="modal-header">
            <div>
              <div class="eyebrow">COMMUTER PROFILE</div>
              <h2>Settings — ${this._escape(s.commuter_name || "Commuter")}</h2>
            </div>
            <button class="icon-btn" type="button" data-close-settings="1" title="Close">✕</button>
          </div>

          <form id="profile-settings-form" class="settings-form">
            <div class="form-grid">
              <label class="field">
                <span>Commuter Name</span>
                <input name="commuter_name" required value="${this._escape(s.commuter_name)}" />
              </label>
              <label class="field">
                <span>Device Tracker / Person</span>
                <select name="tracker_entity">${trackerOpts}</select>
              </label>
              <label class="field">
                <span>Commuter Notify Service</span>
                <select name="commuter_notify_service">${commuterNotifyOpts}</select>
              </label>
              <label class="field">
                <span>Partner Notify Service (Homebound only)</span>
                <select name="partner_notify_service">${partnerNotifyOpts}</select>
              </label>
              <label class="field">
                <span>Home Station CRS</span>
                <input name="home_station" required maxlength="3" value="${this._escape(s.home_station)}" />
              </label>
              <label class="field">
                <span>Destination / Work Station CRS</span>
                <input name="work_station" required maxlength="3" value="${this._escape(s.work_station)}" />
              </label>
              <label class="field">
                <span>Primary Interchange CRS (blank = direct)</span>
                <input name="primary_via" maxlength="3" value="${this._escape(s.primary_via)}" />
              </label>
              <label class="field">
                <span>Fallback Interchange CRS (blank = direct)</span>
                <input name="fallback_via" maxlength="3" value="${this._escape(s.fallback_via)}" />
              </label>
              <label class="field">
                <span>Approach Radius (m)</span>
                <input type="number" name="approach_radius_m" min="300" max="5000" step="100" value="${this._escape(s.approach_radius_m)}" />
              </label>
              <label class="field">
                <span>Prompt Timeout (min)</span>
                <input type="number" name="response_timeout_min" min="2" max="30" value="${this._escape(s.response_timeout_min)}" />
              </label>
              <label class="field">
                <span>Min Platform Change (sec)</span>
                <input type="number" name="min_change_sec" min="60" max="600" step="15" value="${this._escape(s.min_change_sec)}" />
              </label>
              <label class="field">
                <span>Door-Close Cutoff (sec)</span>
                <input type="number" name="door_close_sec" min="0" max="90" step="5" value="${this._escape(s.door_close_sec)}" />
              </label>
              <label class="field">
                <span>Partner Delay Alert (min)</span>
                <input type="number" name="delay_alert_min" min="2" max="30" value="${this._escape(s.delay_alert_min)}" />
              </label>
              <label class="field">
                <span>Short-Form Threshold (≤ coaches)</span>
                <input type="number" name="short_form_coaches" min="2" max="8" value="${this._escape(s.short_form_coaches)}" />
              </label>
              <label class="field">
                <span>Outbound Window (Start–End Hour)</span>
                <div class="inline-pair">
                  <input type="number" name="morning_start_hour" min="4" max="11" value="${this._escape(s.morning_start_hour)}" />
                  <span>to</span>
                  <input type="number" name="morning_end_hour" min="7" max="14" value="${this._escape(s.morning_end_hour)}" />
                </div>
              </label>
              <label class="field">
                <span>Homebound Window (Start–End Hour)</span>
                <div class="inline-pair">
                  <input type="number" name="evening_start_hour" min="12" max="20" value="${this._escape(s.evening_start_hour)}" />
                  <span>to</span>
                  <input type="number" name="evening_end_hour" min="18" max="23" value="${this._escape(s.evening_end_hour)}" />
                </div>
              </label>
            </div>

            <div class="modal-footer">
              <button class="btn btn-secondary" type="button" data-close-settings="1">Cancel</button>
              <button class="btn btn-primary" type="submit" ${this._savingSettings ? "disabled" : ""}>
                ${this._savingSettings ? "Saving…" : "Save Profile"}
              </button>
            </div>
          </form>
        </div>
      </div>
    `;
  }

  _render() {
    const cfg = this._state?.config || {};
    const journey = this._state?.journey || null;
    const rec =
      this._direction === "homebound" ? this._state?.homebound : this._state?.outbound;

    const homeCrs = cfg.home_station || "ASN";
    const workCrs = cfg.work_station || "WAT";

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          min-height: 100vh;
          background: var(--primary-background-color, #111);
          color: var(--primary-text-color, #eee);
          font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif);
        }
        .topbar {
          display: flex;
          align-items: center;
          justify-content: space-between;
          padding: 12px 16px;
          background: var(--app-header-background-color, var(--primary-color, #03a9f4));
          color: var(--app-header-text-color, #fff);
          position: sticky;
          top: 0;
          z-index: 10;
        }
        .topbar-left {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .topbar h1 {
          margin: 0;
          font-size: 1.2rem;
          font-weight: 500;
        }
        .container {
          max-width: 920px;
          margin: 0 auto;
          padding: 16px;
          display: flex;
          flex-direction: column;
          gap: 14px;
        }
        .tabs {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 8px;
          background: var(--card-background-color, #1c1c1c);
          padding: 6px;
          border-radius: 12px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
        }
        .tab-btn {
          border: none;
          padding: 10px 12px;
          border-radius: 8px;
          font-size: 0.95rem;
          font-weight: 500;
          cursor: pointer;
          background: transparent;
          color: var(--secondary-text-color, #aaa);
        }
        .tab-btn.active {
          background: var(--primary-color, #03a9f4);
          color: #fff;
        }
        .card {
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
          border-radius: 12px;
          padding: 16px;
        }
        .active-card {
          border-color: var(--primary-color, #03a9f4);
        }
        .card-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          gap: 12px;
          flex-wrap: wrap;
        }
        .eyebrow {
          font-size: 0.72rem;
          letter-spacing: 0.08em;
          color: var(--primary-color, #03a9f4);
          font-weight: 600;
        }
        h2, h3 { margin: 4px 0 8px 0; font-weight: 500; }
        .kpi-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
          gap: 10px;
          margin: 12px 0;
        }
        .kpi {
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          padding: 10px 12px;
          border-radius: 8px;
          display: flex;
          flex-direction: column;
        }
        .kpi-label { font-size: 0.75rem; color: var(--secondary-text-color, #aaa); }
        .kpi-value { font-size: 1.15rem; font-weight: 600; margin-top: 2px; }
        .kpi-sub { font-size: 0.8rem; color: var(--secondary-text-color, #aaa); }
        .alert-banner {
          padding: 12px 14px;
          border-radius: 10px;
          font-size: 0.92rem;
          line-height: 1.4;
        }
        .alert-info {
          background: rgba(3, 169, 244, 0.14);
          border: 1px solid rgba(3, 169, 244, 0.4);
        }
        .alert-warn {
          background: rgba(255, 152, 0, 0.15);
          border: 1px solid rgba(255, 152, 0, 0.45);
          margin: 8px 0;
        }
        .alert-danger {
          background: rgba(244, 67, 54, 0.15);
          border: 1px solid rgba(244, 67, 54, 0.5);
        }
        .disruption-detail {
          margin-top: 4px;
          font-size: 0.85rem;
          opacity: 0.9;
        }
        .options-list {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .option-card {
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.1));
          border-radius: 12px;
          padding: 14px 16px;
          display: flex;
          flex-direction: column;
          gap: 8px;
        }
        .option-locked {
          border-color: var(--success-color, #4caf50);
          box-shadow: 0 0 0 1px var(--success-color, #4caf50);
        }
        .option-dim { opacity: 0.72; }
        .option-top {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .dep-block { min-width: 72px; }
        .dep-time { display: block; font-size: 1.35rem; font-weight: 700; }
        .dep-status { font-size: 0.78rem; font-weight: 500; }
        .status-ok { color: var(--success-color, #4caf50); }
        .status-warn { color: var(--warning-color, #ff9800); }
        .status-bad { color: var(--error-color, #f44336); }
        .route-block { flex: 1; }
        .route-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .route-sub { font-size: 0.82rem; color: var(--secondary-text-color, #aaa); margin-top: 2px; }
        .arr-block { text-align: right; min-width: 68px; }
        .arr-label { display: block; font-size: 0.72rem; color: var(--secondary-text-color, #aaa); }
        .arr-time { font-size: 1.2rem; font-weight: 600; }
        .leg2-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          flex-wrap: wrap;
          font-size: 0.86rem;
          padding-top: 6px;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .option-note { font-size: 0.8rem; color: var(--secondary-text-color, #aaa); }
        .option-note.warn { color: var(--warning-color, #ff9800); }
        .option-footer { display: flex; justify-content: flex-end; margin-top: 2px; }
        .plat-pill {
          display: inline-block;
          background: var(--primary-color, #03a9f4);
          color: #fff;
          font-size: 0.75rem;
          font-weight: 600;
          padding: 2px 8px;
          border-radius: 999px;
        }
        .plat-pill.small { font-size: 0.7rem; padding: 1px 6px; }
        .badges { display: flex; gap: 6px; flex-wrap: wrap; }
        .badge {
          display: inline-block;
          font-size: 0.75rem;
          font-weight: 600;
          padding: 3px 8px;
          border-radius: 999px;
        }
        .badge-ok { background: rgba(76, 175, 80, 0.2); color: #66bb6a; }
        .badge-warn { background: rgba(255, 152, 0, 0.22); color: #ffa726; }
        .badge-danger { background: rgba(244, 67, 54, 0.22); color: #ef5350; }
        .badge-direct { background: rgba(3, 169, 244, 0.2); color: #29b6f6; }
        .badge-muted { background: rgba(158, 158, 158, 0.2); color: #bdbdbd; }
        .conn-box {
          display: flex;
          justify-content: space-between;
          align-items: center;
          flex-wrap: wrap;
          gap: 8px;
          padding: 10px 12px;
          border-radius: 8px;
          background: var(--secondary-background-color, rgba(255,255,255,0.04));
          margin: 8px 0;
        }
        .timeline {
          margin: 12px 0;
          display: flex;
          flex-direction: column;
          gap: 6px;
          border-left: 2px solid var(--divider-color, rgba(255,255,255,0.15));
          padding-left: 14px;
        }
        .cp-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 0.86rem;
          position: relative;
        }
        .cp-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          position: absolute;
          left: -19px;
          background: var(--secondary-text-color, #888);
        }
        .cp-passed { opacity: 0.55; }
        .cp-passed .cp-dot { background: var(--success-color, #4caf50); }
        .cp-next { font-weight: 700; color: var(--primary-color, #03a9f4); }
        .cp-next .cp-dot { background: var(--primary-color, #03a9f4); transform: scale(1.3); }
        .cp-cancelled { text-decoration: line-through; color: var(--error-color, #f44336); }
        .action-row {
          display: flex;
          gap: 8px;
          flex-wrap: wrap;
          margin-top: 12px;
        }
        .btn {
          border: none;
          border-radius: 8px;
          padding: 8px 14px;
          font-size: 0.86rem;
          font-weight: 600;
          cursor: pointer;
        }
        .btn:disabled { opacity: 0.6; cursor: default; }
        .btn-primary { background: var(--primary-color, #03a9f4); color: #fff; }
        .btn-secondary {
          background: var(--secondary-background-color, rgba(255,255,255,0.1));
          color: var(--primary-text-color, #eee);
        }
        .btn-danger { background: rgba(244, 67, 54, 0.2); color: #ef5350; }
        .btn-ghost {
          background: rgba(255,255,255,0.18);
          color: #fff;
        }
        .log-list { display: flex; flex-direction: column; gap: 6px; }
        .log-row { display: flex; align-items: center; gap: 8px; font-size: 0.84rem; }
        .log-time { font-family: monospace; color: var(--secondary-text-color, #aaa); }
        .empty { text-align: center; color: var(--secondary-text-color, #aaa); }
        .dr-header { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
        .dr-header h3 { margin: 0; }
        .dr-badge {
          font-size: 0.75rem;
          font-weight: 600;
          padding: 2px 8px;
          border-radius: 10px;
          background: rgba(255,152,0,0.2);
          color: var(--warning-color, #ff9800);
        }
        .dr-badge-ok {
          background: rgba(76,175,80,0.15);
          color: var(--success-color, #4caf50);
        }
        .dr-list { display: flex; flex-direction: column; gap: 6px; }
        .dr-row {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          gap: 12px;
          padding: 8px 10px;
          border-radius: 8px;
          background: var(--secondary-background-color, rgba(255,255,255,0.05));
          font-size: 0.83rem;
        }
        .dr-claimed { opacity: 0.55; }
        .dr-left { display: flex; flex-direction: column; gap: 2px; flex: 1; min-width: 0; }
        .dr-date { font-weight: 600; }
        .dr-route { color: var(--secondary-text-color, #aaa); }
        .dr-times { font-family: monospace; font-size: 0.8rem; color: var(--secondary-text-color, #aaa); }
        .dr-right { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; white-space: nowrap; }
        .dr-delay { font-weight: 700; font-size: 0.88rem; }
        .dr-claim-label {
          display: flex;
          align-items: center;
          gap: 5px;
          cursor: pointer;
          font-size: 0.78rem;
          color: var(--secondary-text-color, #aaa);
        }
        .dr-claim-cb { cursor: pointer; accent-color: var(--success-color, #4caf50); }
        .dr-claim-btn { padding: 4px 10px; font-size: 0.78rem; }
        .claim-card {
          margin: 2px 0 6px 0;
          border: 1px solid var(--primary-color, #03a9f4);
          border-radius: 8px;
          overflow: hidden;
          font-size: 0.83rem;
        }
        .claim-card-head {
          display: flex;
          justify-content: space-between;
          align-items: center;
          padding: 7px 10px;
          background: rgba(3,169,244,0.1);
          font-weight: 600;
          font-size: 0.8rem;
          color: var(--primary-color, #03a9f4);
        }
        .cc-portal-btn { padding: 4px 10px; font-size: 0.78rem; text-decoration: none; }
        .cc-fields { display: flex; flex-direction: column; }
        .cc-row {
          display: flex;
          align-items: center;
          gap: 8px;
          padding: 5px 10px;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .cc-label { width: 130px; flex-shrink: 0; color: var(--secondary-text-color, #aaa); }
        .cc-value { flex: 1; font-family: monospace; }
        .cc-copy {
          flex-shrink: 0;
          padding: 2px 8px;
          font-size: 0.75rem;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.2));
          border-radius: 5px;
          background: transparent;
          color: var(--secondary-text-color, #aaa);
          cursor: pointer;
        }
        .cc-copied { color: var(--success-color, #4caf50); border-color: var(--success-color, #4caf50); }
        /* Live Trains */
        .lt-card { position: relative; }
        .lt-heading { margin: 0 0 12px; font-size: 1rem; font-weight: 600; }
        .lt-form { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
        .lt-field-wrap { display: flex; gap: 10px; flex: 1; flex-wrap: wrap; }
        .lt-field { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 160px; position: relative; }
        .lt-label { font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .lt-optional { font-weight: 400; opacity: 0.7; }
        .lt-input {
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: var(--primary-text-color, #eee);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.16));
          border-radius: 8px;
          padding: 8px 10px;
          font-size: 0.92rem;
          width: 100%;
          box-sizing: border-box;
        }
        .lt-search-btn { align-self: flex-end; white-space: nowrap; }
        .lt-suggest {
          position: absolute;
          top: 100%;
          left: 0; right: 0;
          z-index: 20;
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.18));
          border-radius: 8px;
          margin-top: 2px;
          list-style: none;
          padding: 4px 0;
          max-height: 220px;
          overflow-y: auto;
        }
        .lt-suggest-item {
          padding: 7px 12px;
          cursor: pointer;
          font-size: 0.88rem;
          display: flex;
          justify-content: space-between;
          gap: 8px;
        }
        .lt-suggest-item:hover { background: rgba(255,255,255,0.08); }
        .lt-crs { font-family: monospace; font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .lt-results { margin-top: 14px; }
        .lt-results-title { font-size: 0.82rem; color: var(--secondary-text-color, #aaa); margin-bottom: 8px; font-weight: 600; }
        .lt-row {
          display: flex;
          flex-direction: column;
          gap: 3px;
          padding: 8px 0;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.08));
        }
        .lt-row.lt-cancelled { opacity: 0.55; }
        .lt-row-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .lt-time { font-weight: 700; font-size: 1rem; min-width: 42px; font-family: monospace; }
        .lt-dest { flex: 1; font-weight: 500; }
        .lt-status { font-size: 0.8rem; }
        .lt-platform { font-size: 0.78rem; background: rgba(255,255,255,0.08); border-radius: 4px; padding: 2px 6px; }
        .lt-coaches { font-size: 0.78rem; color: var(--secondary-text-color, #aaa); }
        .lt-cps { font-size: 0.75rem; color: var(--secondary-text-color, #aaa); line-height: 1.4; }
        .lt-reason { font-size: 0.75rem; color: var(--warning-color, #ff9800); margin-top: 2px; }
        .commuter-bar {
          display: flex;
          gap: 8px;
          flex-wrap: wrap;
        }
        .commuter-pill {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          border: 1px solid var(--divider-color, rgba(255,255,255,0.14));
          background: var(--card-background-color, #1c1c1c);
          color: var(--primary-text-color, #eee);
          padding: 8px 14px;
          border-radius: 999px;
          font-size: 0.9rem;
          font-weight: 500;
          cursor: pointer;
        }
        .commuter-pill.active {
          border-color: var(--primary-color, #03a9f4);
          background: rgba(3, 169, 244, 0.18);
        }
        .pill-route {
          font-size: 0.78rem;
          color: var(--secondary-text-color, #aaa);
        }
        .live-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: var(--success-color, #4caf50);
        }
        .topbar-right {
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .icon-btn {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          width: 36px;
          height: 36px;
          border: none;
          border-radius: 8px;
          background: rgba(255,255,255,0.18);
          color: inherit;
          cursor: pointer;
          font-size: 1rem;
        }
        .icon-btn svg { width: 20px; height: 20px; fill: currentColor; }
        .modal-backdrop {
          position: fixed;
          inset: 0;
          background: rgba(0, 0, 0, 0.65);
          z-index: 50;
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 16px;
        }
        .modal-card {
          background: var(--card-background-color, #1c1c1c);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.15));
          border-radius: 14px;
          width: 100%;
          max-width: 680px;
          max-height: 88vh;
          overflow-y: auto;
          padding: 18px 20px;
        }
        .modal-header {
          display: flex;
          justify-content: space-between;
          align-items: flex-start;
          margin-bottom: 12px;
        }
        .modal-header .icon-btn {
          background: var(--secondary-background-color, rgba(255,255,255,0.08));
        }
        .form-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
          gap: 12px;
        }
        .field {
          display: flex;
          flex-direction: column;
          gap: 5px;
          font-size: 0.82rem;
          color: var(--secondary-text-color, #aaa);
        }
        .field input,
        .field select {
          background: var(--secondary-background-color, rgba(255,255,255,0.06));
          color: var(--primary-text-color, #eee);
          border: 1px solid var(--divider-color, rgba(255,255,255,0.16));
          border-radius: 8px;
          padding: 8px 10px;
          font-size: 0.92rem;
        }
        .field select option {
          background: var(--card-background-color, #1c1c1c);
          color: var(--primary-text-color, #eee);
        }
        .inline-pair {
          display: flex;
          align-items: center;
          gap: 8px;
        }
        .inline-pair input { flex: 1; min-width: 0; }
        .modal-footer {
          display: flex;
          justify-content: flex-end;
          gap: 10px;
          margin-top: 18px;
          padding-top: 12px;
          border-top: 1px solid var(--divider-color, rgba(255,255,255,0.1));
        }
      </style>

      <header class="topbar">
        <div class="topbar-left">
          ${this._narrow ? `<ha-menu-button></ha-menu-button>` : ""}
          <h1>Train Tracker${
            cfg.commuter_name ? ` — ${this._escape(cfg.commuter_name)}` : ""
          }</h1>
        </div>
        <div class="topbar-right">
          <button class="btn btn-ghost" data-action="refresh" ${this._refreshing ? "disabled" : ""}>
            ${this._refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <button
            class="icon-btn"
            data-open-settings="1"
            title="Settings for ${this._escape(cfg.commuter_name || "selected commuter")}"
            aria-label="Commuter Profile Settings"
          >
            <svg viewBox="0 0 24 24"><path d="M19.14,12.94c0.04-0.3,0.06-0.61,0.06-0.94c0-0.32-0.02-0.64-0.07-0.94l2.03-1.58c0.18-0.14,0.23-0.41,0.12-0.61 l-1.92-3.32c-0.12-0.22-0.37-0.29-0.59-0.22l-2.39,0.96c-0.5-0.38-1.03-0.7-1.62-0.94L14.4,2.81c-0.04-0.24-0.24-0.41-0.48-0.41 h-3.84c-0.24,0-0.43,0.17-0.47,0.41L9.25,5.35C8.66,5.59,8.12,5.92,7.63,6.29L5.24,5.33c-0.22-0.08-0.47,0-0.59,0.22L2.74,8.87 C2.62,9.08,2.66,9.34,2.86,9.48l2.03,1.58C4.84,11.36,4.8,11.69,4.8,12s0.02,0.64,0.07,0.94l-2.03,1.58 c-0.18,0.14-0.23,0.41-0.12,0.61l1.92,3.32c0.12,0.22,0.37,0.29,0.59,0.22l2.39-0.96c0.5,0.38,1.03,0.7,1.62,0.94l0.36,2.54 c0.05,0.24,0.24,0.41,0.48,0.41h3.84c0.24,0,0.44-0.17,0.47-0.41l0.36-2.54c0.59-0.24,1.13-0.56,1.62-0.94l2.39,0.96 c0.22,0.08,0.47,0,0.59-0.22l1.92-3.32c0.12-0.22,0.07-0.47-0.12-0.61L19.14,12.94z M12,15.6c-1.98,0-3.6-1.62-3.6-3.6 s1.62-3.6,3.6-3.6s3.6,1.62,3.6,3.6S13.98,15.6,12,15.6z"/></svg>
          </button>
        </div>
      </header>

      <main class="container">
        ${this._renderCommuterSwitcher()}
        ${this._error ? `<div class="alert-banner alert-danger">${this._escape(this._error)}</div>` : ""}

        ${this._renderActiveJourney(journey)}

        <div class="tabs">
          <button
            class="tab-btn ${this._direction === "outbound" ? "active" : ""}"
            data-direction="outbound"
          >
            Outbound (${this._escape(homeCrs)} → ${this._escape(workCrs)})
          </button>
          <button
            class="tab-btn ${this._direction === "homebound" ? "active" : ""}"
            data-direction="homebound"
          >
            Homebound (${this._escape(workCrs)} → ${this._escape(homeCrs)})
          </button>
        </div>

        ${
          this._liveMode
            ? this._renderLiveTrains()
            : this._loading
            ? `<div class="card empty">Loading live rail data…</div>`
            : this._renderOptions(rec, journey)
        }

        ${this._liveMode ? "" : this._renderLog(journey)}
        <div class="dr-section-host">${(() => { try { return this._renderDelayRepay(); } catch(e) { console.error("[TrainTracker] delay repay render error:", e); return ""; } })()}</div>
      </main>
      ${this._renderSettingsModal()}
    `;

    // Wire up HA mobile menu button if narrow
    const menuBtn = this.shadowRoot.querySelector("ha-menu-button");
    if (menuBtn) {
      menuBtn.hass = this._hass;
      menuBtn.narrow = this._narrow;
    }

    // Wire up commuter switcher
    this.shadowRoot.querySelectorAll("[data-entry-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._selectedEntryId = btn.getAttribute("data-entry-id");
        window.localStorage.setItem("train_tracker_entry_id", this._selectedEntryId);
        this._liveMode = false;
        this._fetchState();
      });
    });

    // Wire up Live Trains tab
    const liveBtn = this.shadowRoot.querySelector("[data-live-trains]");
    if (liveBtn) {
      liveBtn.addEventListener("click", () => {
        this._liveMode = true;
        this._render();
      });
    }

    // Wire up buttons
    this.shadowRoot.querySelectorAll("[data-direction]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._direction = btn.getAttribute("data-direction");
        this._render();
      });
    });

    this.shadowRoot.querySelectorAll("[data-select-option]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const optionId = btn.getAttribute("data-select-option");
        this._callAction("train_tracker/select_option", {
          option_id: optionId,
          direction: this._direction,
        });
      });
    });

    const actionMap = {
      refresh: "train_tracker/refresh",
      cancel: "train_tracker/cancel_journey",
      stop_interchange: "train_tracker/stop_at_interchange",
      send_update: "train_tracker/send_update",
    };
    Object.entries(actionMap).forEach(([key, wsType]) => {
      const el = this.shadowRoot.querySelector(`[data-action="${key}"]`);
      if (el) el.addEventListener("click", () => this._callAction(wsType));
    });

    const openSettingsBtn = this.shadowRoot.querySelector("[data-open-settings]");
    if (openSettingsBtn) {
      openSettingsBtn.addEventListener("click", () => this._openSettings());
    }

    this.shadowRoot.querySelectorAll("[data-close-settings]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._settingsOpen = false;
        this._render();
      });
    });

    const backdrop = this.shadowRoot.querySelector("[data-close-backdrop]");
    if (backdrop) {
      backdrop.addEventListener("click", (ev) => {
        if (ev.target === backdrop) {
          this._settingsOpen = false;
          this._render();
        }
      });
    }

    const settingsForm = this.shadowRoot.querySelector("#profile-settings-form");
    if (settingsForm) {
      settingsForm.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._saveSettings(settingsForm);
      });
    }

    this._wireDelayRepay();
    this._wireLiveTrains();
  }

  _wireLiveTrains() {
    if (!this._liveMode) return;

    const fromInput = this.shadowRoot.querySelector("#lt-from");
    const toInput   = this.shadowRoot.querySelector("#lt-to");
    const searchBtn = this.shadowRoot.querySelector("#lt-search");

    if (fromInput) {
      fromInput.addEventListener("input", () => {
        this._liveFrom = fromInput.value;
        this._updateLiveSuggestions();
      });
    }
    if (toInput) {
      toInput.addEventListener("input", () => {
        this._liveTo = toInput.value;
        this._updateLiveSuggestions();
      });
    }
    if (searchBtn) {
      searchBtn.addEventListener("click", () => {
        const from = this._resolveCrs(this._liveFrom);
        const to   = this._resolveCrs(this._liveTo);
        if (from) this._searchLiveTrains(from, to || null);
      });
    }

    // Block HA global shortcuts (Assist etc.) and handle Enter
    [fromInput, toInput].forEach((el) => {
      if (!el) return;
      el.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") {
          const from = this._resolveCrs(this._liveFrom);
          const to   = this._resolveCrs(this._liveTo);
          if (from) this._searchLiveTrains(from, to || null);
        }
      });
    });
  }

  _updateLiveSuggestions() {
    const stationMatch = (q) => {
      const u = q.trim().toUpperCase();
      if (!u) return [];
      const exact = LIVE_STATIONS.filter(([crs]) => crs === u);
      if (exact.length) return exact;
      return LIVE_STATIONS.filter(
        ([crs, name]) => crs.startsWith(u) || name.toUpperCase().includes(u)
      ).slice(0, 8);
    };

    const renderItems = (id, items) => {
      const ul = this.shadowRoot.querySelector(`#${id}`);
      if (!ul) return;
      ul.innerHTML = items
        .map(([crs, name]) => `<li class="lt-suggest-item" data-crs="${crs}" data-list="${id}">${name} <span class="lt-crs">${crs}</span></li>`)
        .join("");
      ul.hidden = items.length === 0;
      // Re-wire clicks on new items
      ul.querySelectorAll(".lt-suggest-item").forEach((li) => {
        li.addEventListener("click", () => {
          const crs  = li.getAttribute("data-crs");
          const list = li.getAttribute("data-list");
          if (list === "lt-from-list") {
            this._liveFrom = crs;
            const inp = this.shadowRoot.querySelector("#lt-from");
            if (inp) inp.value = crs;
          } else {
            this._liveTo = crs;
            const inp = this.shadowRoot.querySelector("#lt-to");
            if (inp) inp.value = crs;
          }
          ul.hidden = true;
          ul.innerHTML = "";
          if (this._liveFrom.length >= 2) {
            const from = this._resolveCrs(this._liveFrom);
            const to   = this._resolveCrs(this._liveTo);
            if (from) this._searchLiveTrains(from, to || null);
          }
        });
      });
    };

    renderItems("lt-from-list", this._liveFrom.length >= 2 ? stationMatch(this._liveFrom) : []);
    renderItems("lt-to-list",   this._liveTo.length   >= 2 ? stationMatch(this._liveTo)   : []);
  }

  _resolveCrs(val) {
    const v = val.trim().toUpperCase();
    if (!v) return null;
    // If it looks like a valid 3-letter CRS, use directly
    if (/^[A-Z]{2,4}$/.test(v)) return v;
    // Otherwise try to match the first station name hit
    const hit = LIVE_STATIONS.find(([, name]) => name.toUpperCase().includes(v));
    return hit ? hit[0] : v.slice(0, 3) || null;
  }

  _updateDelayRepaySection() {
    const section = this.shadowRoot?.querySelector(".dr-section-host");
    if (!section) return;
    try {
      section.innerHTML = this._renderDelayRepay();
      this._wireDelayRepay();
    } catch (e) {
      console.error("[TrainTracker] delay repay render error:", e);
    }
  }

  _wireDelayRepay() {
    const root = this.shadowRoot?.querySelector(".dr-section-host") || this.shadowRoot;
    if (!root) return;

    root.querySelectorAll(".dr-claim-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        const delayId = cb.getAttribute("data-delay-id");
        const claimed = cb.getAttribute("data-claimed") === "1";
        this._toggleDelayRepayClaimed(delayId, claimed);
      });
    });

    root.querySelectorAll(".dr-claim-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = parseInt(btn.getAttribute("data-claim-entry-idx"), 10);
        const entry = (this._delayRepayEntries || [])[idx];
        if (entry) this._toggleClaimExpand(entry.id);
      });
    });

    root.querySelectorAll(".cc-copy").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id  = btn.getAttribute("data-copy-id");
        const key = btn.getAttribute("data-copy-key");
        const val = btn.getAttribute("data-copy-val");
        this._copyField(`${id}:${key}`, val);
      });
    });
  }
}

if (!customElements.get("train-tracker-panel")) {
  customElements.define("train-tracker-panel", TrainTrackerPanel);
}
