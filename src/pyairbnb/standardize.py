import re
import pyairbnb.utils as utils
import base64

regex_number =  re.compile(r'\d+')
            
def from_map_search(resultRaw):
    mapResults = utils.get_nested_value(resultRaw,"data.presentation.staysSearch.mapResults.mapSearchResults","")
    idsMap = utils.get_nested_value(resultRaw,"data.presentation.staysSearch.mapResults.staysInViewport",{})
    datas = []
    for index, result in enumerate(mapResults):
        type_name = utils.get_nested_value(result,"__typename","")
        if type_name!="StaySearchResult":
            continue
        pr = utils.get_nested_value(result,"structuredDisplayPrice",{})
        id = 0
        if index<len(idsMap):
            idData = idsMap[index]
            id = int(utils.get_nested_value(idData,"listingId",0))
        data = {
            "room_id":  id,
            "category": "",#can't find it on the new data returned by airbnb
            "structuredContent": utils.get_nested_value(result,"structuredContent",{}), #new data that could be usefull
            "passportData": utils.get_nested_value(result,"passportData",{}), #new data that could be usefull
            "paymentMessages": utils.get_nested_value(result,"paymentMessages",{}), #new data that could be usefull
            "kind":     "", #can't find it on the new data returned by airbnb
            "name":     utils.get_nested_value(result,"demandStayListing.description.name.localizedStringWithTranslationPreference",""),
            "title":    utils.get_nested_value(result,"title",""),
            "type":     "",#can't find it on the new data returned by airbnb
            "long_stay_discount":{},
            "fee":{
                "airbnb":{},
                "cleaning":{},
            },
            "price": {
                "unit":{
                    "qualifier":  utils.get_nested_value(pr,"primaryLine.qualifier","") 
                },
                "total":{},
                "break_down":[],
            },
            "rating":{
                "value":0,
                "reviewCount": 0,
            },
            "images": [],
            "badges": [],
            "coordinates":{
                "latitude": utils.get_nested_value(result,"demandStayListing.location.coordinate.latitude",0),
                "longitud": utils.get_nested_value(result,"demandStayListing.location.coordinate.longitude",0),
            },
        }
        for badge in utils.get_nested_value(result,"formattedBadges",[]):
            data["badges"].append(utils.get_nested_value(badge,"loggingContext.badgeType",""))

        avgRatingLocalized = utils.get_nested_value(result,"avgRatingLocalized","")
        splited = avgRatingLocalized.split(" ")
        if len(splited)==2:
            splited[0] = splited[0].replace(",",".")
            rating = float(splited[0])
            data["rating"]["value"]=rating
            reviewCount = regex_number.search(splited[1]).group()
            data["rating"]["reviewCount"]=reviewCount
        price_to_use = utils.get_nested_value(pr,"primaryLine.originalPrice","")
        if price_to_use=="":
              price_to_use = utils.get_nested_value(pr,"primaryLine.price","")

        if price_to_use!="": 
            amount, currency = utils.parse_price_symbol(price_to_use)
            data["price"]["unit"]["curency_symbol"]=currency
            data["price"]["unit"]["amount"]=amount   

        discountedPrice=utils.get_nested_value(pr,"primaryLine.discountedPrice","")
        if discountedPrice!="":
            amount, _ = utils.parse_price_symbol(discountedPrice)
            data["price"]["unit"]["discount"]=amount

        splited = utils.get_nested_value(pr,"secondaryLine.price","").split(" ")
        price_to_use=""
        match len(splited):
            case 1:
                if len(splited[0])!=0:
                    print("price error: ",splited )
            case 2:
                price_to_use=splited[0]
            case 3:
                splited = splited[:len(splited)-1]
                price_to_use = "".join(splited)
            case _:
                continue

        amount, currency = utils.parse_price_symbol(price_to_use)
        data["price"]["total"]["currency_symbol"]=currency
        data["price"]["total"]["amount"]=amount
        for image_data in utils.get_nested_value(result,"contextualPictures",[]):
            img={"url": utils.get_nested_value(image_data,"picture","")}
            data["images"].append(img)   
        for price_detail in utils.get_nested_value(pr,"explanationData.priceDetails",[]):
            if "items" not in price_detail:
                continue
            for item in utils.get_nested_value(price_detail,"items",[]): 
                amount, currency = utils.parse_price_symbol(item["priceString"])
                data["price"]["break_down"].append({"description":item["description"],"amount":amount,"currency":currency})
                match item["__typename"]:
                    case "DiscountedExplanationLineItem":
                        match item["description"]:
                            case "Long stay discount":
                                data["long_stay_discount"]["amount"]=amount
                                data["long_stay_discount"]["currency_symbol"]=currency
                    case "DefaultExplanationLineItem":
                        match item["description"]:
                            case "Cleaning fee":
                                data["fee"]["cleaning"]["amount"]=amount
                                data["fee"]["cleaning"]["currency_symbol"]=currency
                            case "Airbnb service fee":
                                data["fee"]["airbnb"]["amount"]=amount
                                data["fee"]["airbnb"]["currency_symbol"]=currency
        datas.append(data)

    return datas
        

# data.node.spaceType -> the roomType wording eventDataLogging used. ENTIRE_HOME and PRIVATE_ROOM
# were seen on live pages; the other two are Airbnb's remaining room types. Unknown values pass through.
_SPACE_TYPE_TO_ROOM_TYPE = {
    "ENTIRE_HOME": "Entire home/apt",
    "PRIVATE_ROOM": "Private room",
    "SHARED_ROOM": "Shared room",
    "HOTEL_ROOM": "Hotel room",
}


def _fill_from_node(node, data):
    """Fill the fields eventDataLogging used to carry from data.node.

    Older room pages sent sections.metadata.loggingContext.eventDataLogging; current ones carry
    the same facts under data.node. home_tier has no counterpart there and stays blank.
    """
    data["coordinates"] = {
        "latitude":  utils.get_nested_value(node,"location.coordinate.latitude",0),
        "longitude": utils.get_nested_value(node,"location.coordinate.longitude",0),
    }
    space_type = node.get("spaceType","") or ""
    data["room_type"] = _SPACE_TYPE_TO_ROOM_TYPE.get(space_type, space_type)
    data["is_super_host"] = utils.get_nested_value(node,"pdpPresentation.hostInfo.passportData.isSuperhost","")
    data["person_capacity"] = node.get("personCapacity",0) or 0

    stats = node.get("listingRatingStats",{}) or {}
    for category in stats.get("categoryRatingStats",[]) or []:
        if not isinstance(category, dict):
            continue
        raw_key = str(category.get("categoryTypeA") or "").lower()
        key = "checking" if raw_key == "checkin" else raw_key
        if key in data["rating"]:
            data["rating"][key] = utils.get_nested_value(category,"value.ratingAverage",0)
    data["rating"]["guest_satisfaction"] = utils.get_nested_value(stats,"overallRatingStats.ratingAverage",0)
    try:
        data["rating"]["review_count"] = int(utils.get_nested_value(stats,"overallRatingStats.ratingCount",0))
    except (TypeError, ValueError):
        data["rating"]["review_count"] = 0


def _images_from_media_tour(node):
    # Titles follow the old PhotoTourModalSection accessibilityLabel format ("Living room image 1").
    images = []
    for stop in utils.get_nested_value(node,"pdpPresentation.mediaTour.stops",[]) or []:
        if not isinstance(stop, dict):
            continue
        room_name = (stop.get("name","") or "").strip()
        image_number = 0
        for item in stop.get("items",[]) or []:
            if not isinstance(item, dict):
                continue
            uri = utils.get_nested_value(item,"image.uri","")
            if not uri:
                continue
            image_number += 1
            title = f"{room_name} image {image_number}" if room_name else f"Image {image_number}"
            images.append({"title": title, "url": uri})
    return images


def _localized_value(value, default=""):
    """Extract localized text from the common Airbnb text wrappers."""
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return default

    for key in (
        "localizedStringWithTranslationPreference",
        "localizedString",
        "localizedContent",
        "text",
        "htmlText",
    ):
        candidate = value.get(key)
        if isinstance(candidate, str) and candidate:
            return candidate

    for key in ("content", "ugcContent", "description"):
        candidate = value.get(key)
        if isinstance(candidate, (dict, str)):
            localized = _localized_value(candidate, "")
            if localized:
                return localized
    return default


def _decode_user_id(value):
    if not value:
        return ""
    if not isinstance(value, str):
        return str(value)
    try:
        decoded = base64.b64decode(value).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return value
    if ":" in decoded:
        return decoded.rsplit(":", 1)[1]
    return decoded or value


def _format_time_as_host(value):
    if not isinstance(value, dict):
        return ""
    years = value.get("years", 0) or 0
    months = value.get("months", 0) or 0
    parts = []
    if years:
        parts.append(f"{years} year{'s' if years != 1 else ''}")
    if months:
        parts.append(f"{months} month{'s' if months != 1 else ''}")
    return " and ".join(parts) + " hosting" if parts else ""


def _fill_remaining_from_node(node, data):
    """Fill legacy fields that current room pages moved under data.node."""
    if not isinstance(node, dict):
        return
    pdp = node.get("pdpPresentation", {}) or {}

    if not data.get("title", ""):
        data["title"] = (
            _localized_value((pdp.get("title", {}) or {}).get("content", ""))
            or _localized_value((node.get("description", {}) or {}).get("name", ""))
        )

    host_info = pdp.get("hostInfo", {}) or {}
    passport = host_info.get("passportData", {}) or {}
    host = data.setdefault("host", {"id": "", "name": "", "joined_on": "", "description": ""})
    if not host.get("id"):
        host["id"] = _decode_user_id(passport.get("userId", ""))
    if not host.get("name"):
        host["name"] = passport.get("name", "") or ""
    if not host.get("joined_on"):
        host["joined_on"] = _format_time_as_host(passport.get("timeAsHost", {}))
    if not host.get("description"):
        host["description"] = _localized_value(host_info.get("about", ""))

    if not data.get("co_hosts"):
        co_hosts = []
        for cohost in node.get("cohosts", []) or []:
            if not isinstance(cohost, dict):
                continue
            co_hosts.append(
                {
                    "id": _decode_user_id(cohost.get("id", "")),
                    "name": cohost.get("displayFirstName", "") or "",
                }
            )
        data["co_hosts"] = co_hosts

    house_rules = data.setdefault("house_rules", {"aditional": "", "general": []})
    if not house_rules.get("general"):
        groups = []
        additional_rules = []
        for group in utils.get_nested_value(pdp, "rules.groupItems", []) or []:
            if not isinstance(group, dict):
                continue
            values = []
            for item in group.get("items", []) or []:
                if not isinstance(item, dict):
                    continue
                values.append(
                    {"title": item.get("title", "") or "", "icon": item.get("icon", "") or ""}
                )
                item_type = str(item.get("type", "") or "")
                description = _localized_value(item.get("description", ""))
                if (
                    "ADDITIONAL" in item_type
                    or "REQUESTS" in item_type
                ) and description:
                    title = item.get("title", "") or "Additional rules"
                    additional_rules.append(f"{title}: {description}")
            groups.append(
                {"title": group.get("title", "") or "", "values": values}
            )
        if groups:
            house_rules["general"] = groups
        if additional_rules and not house_rules.get("aditional"):
            house_rules["aditional"] = "\n\n".join(additional_rules)

    if not data.get("highlights"):
        highlights = []
        for highlight in pdp.get("highlights", []) or []:
            if not isinstance(highlight, dict):
                continue
            title = _localized_value(highlight.get("headline", ""))
            subtitle = _localized_value(highlight.get("body", ""))
            icon = _localized_value(
                utils.get_nested_value(highlight, "icon.imageContent", "")
            )
            if title or subtitle:
                highlights.append(
                    {"title": title, "subtitle": subtitle, "icon": icon}
                )
        data["highlights"] = highlights

    if not data.get("location_descriptions"):
        location = pdp.get("location", {}) or {}
        location_details = (
            location.get("seeAllLocationDetails")
            or location.get("previewLocationDetails")
            or []
        )
        descriptions = []
        for detail in location_details:
            if not isinstance(detail, dict):
                continue
            descriptions.append(
                {
                    "title": detail.get("title", "") or "",
                    "content": _localized_value(detail.get("content", "")),
                }
            )
        data["location_descriptions"] = descriptions

    sub_description = data.setdefault("sub_description", {"title": "", "items": []})
    if not sub_description.get("title") or not sub_description.get("items"):
        overview = pdp.get("overview", {}) or {}
        if not sub_description.get("title"):
            sub_description["title"] = _localized_value(overview.get("title", ""))
        if not sub_description.get("items"):
            sub_description["items"] = [
                localized
                for item in overview.get("items", []) or []
                if (localized := _localized_value(item))
            ]

    if not data.get("is_guest_favorite"):
        data["is_guest_favorite"] = bool(
            utils.get_nested_value(
                node, "contextualizedGuestFavorites.isGuestFavorite", False
            )
        )


def from_details(meta):
    ev = utils.get_nested_value(meta,"data.presentation.stayProductDetailPage.sections.metadata.loggingContext.eventDataLogging",{}) or {}
    data = {
        "coordinates": {
                "latitude":         utils.get_nested_value(ev,"listingLat",0),
                "longitude":        utils.get_nested_value(ev,"listingLng",0),
        },
        "room_type":                utils.get_nested_value(ev,"roomType",""),
        "is_super_host":            utils.get_nested_value(ev,"isSuperhost",""),
        "home_tier":                utils.get_nested_value(ev,"homeTier",""),
        "person_capacity":          utils.get_nested_value(ev,"personCapacity",0),
        "rating":{
            "accuracy":             utils.get_nested_value(ev,"accuracyRating",0),
            "checking":             utils.get_nested_value(ev,"checkinRating",0),
            "cleanliness":          utils.get_nested_value(ev,"cleanlinessRating",0),
            "communication":        utils.get_nested_value(ev,"communicationRating",0),
            "location":             utils.get_nested_value(ev,"locationRating",0),
            "value":                utils.get_nested_value(ev,"valueRating",0),
            "guest_satisfaction":   utils.get_nested_value(ev,"guestSatisfactionOverall",0),
            "review_count":         utils.get_nested_value(ev,"visibleReviewCount",0),
        },
        "house_rules":{
            "aditional":"",
            "general": [],
        },
        "host":{
                "id":"",   
                "name":"",  
                "joined_on":"",  
                "description":"",  
        },
        "sub_description":{
            "title":"",
            "items": [],
        },
        "amenities": [],
        "co_hosts":[],
        "images":[],
        "location_descriptions":[],
        "highlights":[],
    }
    data["is_guest_favorite"] = False

    sections = utils.get_nested_value(meta,"data.presentation.stayProductDetailPage.sections.sections",[])
    for section in sections:
        if "section" in section:
            section_data = utils.get_nested_value(section,"section",{})
            if "isGuestFavorite" in section_data:
                data["is_guest_favorite"] = section_data["isGuestFavorite"]


    sd = utils.get_nested_value(meta,"data.presentation.stayProductDetailPage.sections.sbuiData",{}) or {}
    for section in utils.get_nested_value(sd,"sectionConfiguration.root.sections",[]):
        typeName=utils.get_nested_value(section,"sectionData.__typename","")
        if typeName == "PdpHostOverviewDefaultSection":
            data["host"]={
                "id" :  utils.get_nested_value(section,"sectionData.hostAvatar.loggingEventData.eventData.pdpContext.hostId",""),
                "name": utils.get_nested_value(section,"sectionData.title",""),
            }
        elif typeName == "PdpOverviewV2Section":
            data["sub_description"]["title"]=utils.get_nested_value(section,"sectionData.title","")
            for item in utils.get_nested_value(section,"sectionData.overviewItems",[]):
                data["sub_description"]["items"].append(utils.get_nested_value(item,"title",""))

    for section in utils.get_nested_value(meta,"data.presentation.stayProductDetailPage.sections.sections",[]):
        typeName=utils.get_nested_value(section,"section.__typename","")
        match typeName:
            case "HostProfileSection": 
                data["host"]["id"] = utils.get_nested_value(section,"section.hostAvatar.userID","")
                data["host"]["name"] = utils.get_nested_value(section,"section.title","")
                data["host"]["joined_on"] = utils.get_nested_value(section,"section.subtitle","")
                data["host"]["description"] = utils.get_nested_value(section,"section.hostProfileDescription.htmlText","")
                for cohost in utils.get_nested_value(section,"section.additionalHosts",[]):
                    data["co_hosts"].append({"id":cohost.get("id",""),"name":cohost.get("name","")})
            case "PhotoTourModalSection":  
                for mediaItem in utils.get_nested_value(section,"section.mediaItems",[]):
                    img={
                        "title": mediaItem.get("accessibilityLabel",""),
                        "url": mediaItem.get("baseUrl",""),
                    }
                    data["images"].append(img)
            case "PoliciesSection":        
                for houseRulesSection in utils.get_nested_value(section,"section.houseRulesSections",[]):
                    house_rule={
                        "title": houseRulesSection.get("title",""),
                        "values":[],
                    }
                    for item in houseRulesSection.get("items",[]):
                            if item.get("title","")=="Additional rules":
                                data["house_rules"]["aditional"]=utils.get_nested_value(item,"html.htmlText","")
                                continue
                            house_rule["values"].append({"title":item.get("title","") ,"icon": item.get("icon","")})

                    data["house_rules"]["general"].append(house_rule)
            case "LocationSection":
                for locationDetail in utils.get_nested_value(section,"section.seeAllLocationDetails",[]):
                    seeAllLocationDetail={
                        "title": locationDetail.get("title",""),
                        "content": utils.get_nested_value(locationDetail,"content.htmlText"),
                    }
                    data["location_descriptions"].append(seeAllLocationDetail)
            case "PdpTitleSection":
                    data["title"]=section.get("title","")
                    if data["title"]=="":
                        data["title"]=utils.get_nested_value(section,"section.title",[])
            case "PdpHighlightsSection":
                for highlitingData in utils.get_nested_value(section,"section.highlights",[]):
                    highliting={
                        "title": highlitingData.get("title",""),
                        "subtitle": highlitingData.get("subtitle",""),
                        "icon": highlitingData.get("icon",""),
                    }
                    data["highlights"].append(highliting)
            case "PdpDescriptionSection":
                data["description"]=  utils.get_nested_value(section,"section.htmlDescription.htmlText","")
            case "AmenitiesSection":
                amenities_root = utils.get_nested_value(meta,"data.node.pdpPresentation.amenities",{}) or {}
                groups_raw = (
                    utils.get_nested_value(amenities_root,"seeAllAmenitiesGroups",[])
                    or utils.get_nested_value(amenities_root,"previewAmenitiesGroups",[])
                    or []
                )
                for amenityGroupRaw in groups_raw:
                    group_title = amenityGroupRaw.get("title","") or ""
                    # Airbnb lists excluded amenities under a "not included" group.
                    group_title_lower = group_title.lower()
                    not_included = any(
                        phrase in group_title_lower
                        for phrase in ("not included", "doesn't include", "don't include")
                    )
                    amenityGroup={
                        "title": group_title,
                        "values": [],
                    }
                    for amenityRaw in amenityGroupRaw.get("amenities",[]):
                        amenity = {
                            "title":     amenityRaw.get("title",""),
                            "subtitle":  utils.get_nested_value(amenityRaw,"subtitle.text",""),
                            "icon":      amenityRaw.get("icon",""),
                            "available": False if not_included else amenityRaw.get("available", True),
                        }
                        amenityGroup["values"].append(amenity)
                    data["amenities"].append(amenityGroup)
    # Fill fields that are still blank; primary sections win.
    pdp_sections = utils.get_nested_value(meta,"data.presentation.stayProductDetailPage.sections",{}) or {}
    metadata = utils.get_nested_value(pdp_sections,"metadata",{}) or {}
    seo_title = utils.get_nested_value(metadata,"seoFeatures.title","")
    share_title = utils.get_nested_value(metadata,"sharingConfig.title","")
    if not data.get("title",""):
        data["title"] = seo_title.split(" - ")[0].strip() if seo_title else share_title
    if share_title and not data["sub_description"]["title"]:
        data["sub_description"]["title"] = share_title
    if not data.get("description",""):
        description_parts = []
        for section in utils.get_nested_value(pdp_sections,"sections",[]) or []:
            if section.get("sectionId") == "DESCRIPTION_MODAL":
                for item in utils.get_nested_value(section,"section.items",[]) or []:
                    html_text = (utils.get_nested_value(item,"html.htmlText","") or "").strip()
                    if html_text:
                        header = utils.get_nested_value(item,"title","")
                        description_parts.append(f"{header}: {html_text}" if header else html_text)
        if description_parts:
            data["description"] = "\n\n".join(description_parts)
    node = utils.get_nested_value(meta,"data.node",{}) or {}
    if not ev:
        _fill_from_node(node, data)
    if not any(image["url"] for image in data["images"]):
        data["images"] = _images_from_media_tour(node)
    _fill_remaining_from_node(node, data)
    return data

def decode_listing_id(base64_id: str) -> int:
    if not base64_id:
        return 0
    try:
        decoded = base64.b64decode(base64_id).decode("utf-8")
        match = re.search(r"(\d+)$", decoded)
        if match:
            return int(match.group(1))
    except Exception as e:
        print("Decode error:", e)
    return 0

def from_search(resultRaw):
    results = utils.get_nested_value(resultRaw,"data.presentation.staysSearch.results.searchResults","")
    datas = []
    for result in results:
        type_name = utils.get_nested_value(result,"__typename","")
        if type_name!="StaySearchResult":
            continue
        pr = utils.get_nested_value(result,"structuredDisplayPrice",{})
        id = 0
        id = decode_listing_id(utils.get_nested_value(result,"demandStayListing.id",""))
        data = {
            "room_id":  id,
            "category": "",#can't find it on the new data returned by airbnb
            "structuredContent": utils.get_nested_value(result,"structuredContent",{}), #new data that could be usefull
            "passportData": utils.get_nested_value(result,"passportData",{}), #new data that could be usefull
            "paymentMessages": utils.get_nested_value(result,"paymentMessages",{}), #new data that could be usefull
            "kind":     "", #can't find it on the new data returned by airbnb
            "name":     utils.get_nested_value(result,"demandStayListing.description.name.localizedStringWithTranslationPreference",""),
            "title":    utils.get_nested_value(result,"title",""),
            "type":     "",#can't find it on the new data returned by airbnb
            "long_stay_discount":{},
            "fee":{
                "airbnb":{},
                "cleaning":{},
            },
            "price": {
                "unit":{
                    "qualifier":  utils.get_nested_value(pr,"primaryLine.qualifier","") 
                },
                "total":{},
                "break_down":[],
            },
            "rating":{
                "value":0,
                "reviewCount": 0,
            },
            "images": [],
            "badges": [],
            "coordinates":{
                "latitude": utils.get_nested_value(result,"demandStayListing.location.coordinate.latitude",0),
                "longitud": utils.get_nested_value(result,"demandStayListing.location.coordinate.longitude",0),
            },
        }
        for badge in utils.get_nested_value(result,"badges",[]):
            data["badges"].append(utils.get_nested_value(badge,"loggingContext.badgeType",""))

        avgRatingLocalized = utils.get_nested_value(result,"avgRatingLocalized","")
        splited = avgRatingLocalized.split(" ")
        if len(splited)==2:
            splited[0] = splited[0].replace(",",".")
            rating = float(splited[0])
            data["rating"]["value"]=rating
            reviewCount = regex_number.search(splited[1]).group()
            data["rating"]["reviewCount"]=reviewCount
        price_to_use = utils.get_nested_value(pr,"primaryLine.originalPrice","")
        if price_to_use=="":
              price_to_use = utils.get_nested_value(pr,"primaryLine.price","")

        if price_to_use!="": 
            amount, currency = utils.parse_price_symbol(price_to_use)
            data["price"]["unit"]["curency_symbol"]=currency
            data["price"]["unit"]["amount"]=amount   

        discountedPrice=utils.get_nested_value(pr,"primaryLine.discountedPrice","")
        if discountedPrice!="":
            amount, _ = utils.parse_price_symbol(discountedPrice)
            data["price"]["unit"]["discount"]=amount

        splited = utils.get_nested_value(pr,"secondaryLine.price","").split(" ")
        price_to_use=""
        match len(splited):
            case 1:
                if len(splited[0])!=0:
                    print("price error: ",splited )
            case 2:
                price_to_use=splited[0]
            case 3:
                splited = splited[:len(splited)-1]
                price_to_use = "".join(splited)
            case _:
                continue

        amount, currency = utils.parse_price_symbol(price_to_use)
        data["price"]["total"]["currency_symbol"]=currency
        data["price"]["total"]["amount"]=amount
        for image_data in utils.get_nested_value(result,"contextualPictures",[]):
            img={"url": utils.get_nested_value(image_data,"picture","")}
            data["images"].append(img)   
        for price_detail in utils.get_nested_value(pr,"explanationData.priceDetails",[]):
            if "items" not in price_detail:
                continue
            for item in utils.get_nested_value(price_detail,"items",[]): 
                amount, currency = utils.parse_price_symbol(item["priceString"])
                data["price"]["break_down"].append({"description":item["description"],"amount":amount,"currency":currency})
                match item["__typename"]:
                    case "DiscountedExplanationLineItem":
                        match item["description"]:
                            case "Long stay discount":
                                data["long_stay_discount"]["amount"]=amount
                                data["long_stay_discount"]["currency_symbol"]=currency
                    case "DefaultExplanationLineItem":
                        match item["description"]:
                            case "Cleaning fee":
                                data["fee"]["cleaning"]["amount"]=amount
                                data["fee"]["cleaning"]["currency_symbol"]=currency
                            case "Airbnb service fee":
                                data["fee"]["airbnb"]["amount"]=amount
                                data["fee"]["airbnb"]["currency_symbol"]=currency
        datas.append(data)

    return datas

def encode_room_id(room_id: str, prefix: str = "StayListing") -> str:
    return base64.b64encode(f"{prefix}:{room_id}".encode()).decode()
