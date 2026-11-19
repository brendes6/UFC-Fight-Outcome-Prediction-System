import pandas as pd
from bs4 import BeautifulSoup
from datetime import datetime
from dateutil.parser import parse
import requests
from rebuild_canonical import rebuild_canonical_state
import os
import db
from datetime import date
is_upcoming = False
is_most_recent = True
import time
from scrape_util import get_text_helper, normalize_fighter_tag, parse_height_cm
from fight_detail_stats import parse_fight_detail_stats



def scrape_previous_fights():

    print("Scraping previous fight...")

    # Get most recent event

    scraper_session = requests.Session()
    scraper_session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    })

    ufc_events_url = 'http://ufcstats.com/statistics/events/completed'
    html = get_text_helper(ufc_events_url, scraper_session)

    bs = BeautifulSoup(html, "html.parser")
    rows = bs.find_all("a", href=True)
    url = ""
    count = 0

    for row in rows:
        href = row['href']

        if "event-details" in href:
            count += 1
            if count == 2:
                url = href
                break
    
    current_script_dir = os.path.dirname(os.path.abspath(__file__))

    # Column template comes from the ufc_master table (the schema source of
    # truth), not a static CSV snapshot.
    column_list = db.table_columns("ufc_master")

    df = pd.DataFrame(columns=column_list)
    time.sleep(5)
    html = get_text_helper(url, scraper_session)

    bs=BeautifulSoup(html, 'html.parser')

    
    # Begin scraping

    did_red_lose_list = []
    winner_list = []
    fight_totals_by_fighter = {}
    fight_links = bs.find_all('a', {'class':'b-flag'})
    if not fight_links:
        print("Something went wrong...")
        return
    
    prev_link = ''
    if is_upcoming:
        fight_links = bs.find_all('tr')
        fight_count = len(fight_links) - 1
        for n in range(fight_count):
            did_red_lose_list.append(True)
            winner_list.append('Blue')
            
    else:    
        for n in range(len(fight_links)):

            link = (fight_links[n].attrs['href'])

            if prev_link == link:          #This happens in draws
                pass
            else:
                #Go to the page and figure out who won.
                temp_html = get_text_helper(link, scraper_session)
                bs_temp = BeautifulSoup(temp_html, 'html.parser')
                status_el = bs_temp.find('i', {'class': 'b-fight-details__person-status'})
                fight_result = status_el.get_text().strip() if status_el else 'NC'
                try:
                    fight_totals_by_fighter.update(parse_fight_detail_stats(temp_html))
                except (TypeError, ValueError) as exc:
                    print(f"Could not parse bout totals from {link}: {exc}")
                if fight_result == 'L':
                    did_red_lose_list.append(True)
                    winner_list.append('Blue')
                elif fight_result == 'D':
                    did_red_lose_list.append(False)
                    winner_list.append('Draw')
                elif fight_result == 'NC':
                    did_red_lose_list.append(False)
                    winner_list.append('No Contest')
                else:
                    did_red_lose_list.append(False)
                    winner_list.append('Red')
            prev_link = link

    fights = bs.find_all('td', {'class':'b-fight-details__table-col l-page_align_left'})


    f_count = 0
    fighters_raw = []
    weight_classes_raw = []


    for f in fights:
        
        if f_count%3 == 0 :
            fighters_raw.append(f)
        if f_count%3 == 1:
            weight_classes_raw.append(f)

        f_count=f_count+1


    red_fighter_list = []
    blue_fighter_list = []
    weight_class_list = []

    if is_most_recent:
        for f in fighters_raw:
            temp_fighters = f.find_all('p')
            temp_links = f.find_all('a')
            red_fighter_list.append([temp_fighters[0].get_text().strip(),
                                    temp_links[0].attrs['href']])
            blue_fighter_list.append([temp_fighters[1].get_text().strip(),
                                    temp_links[1].attrs['href']])
    else:
        for f in fighters_raw:
            temp_fighters = f.find_all('p')
            temp_links = f.find_all('a')
            blue_fighter_list.append([temp_fighters[0].get_text().strip(),
                                    temp_links[0].attrs['href']])
            red_fighter_list.append([temp_fighters[1].get_text().strip(),
                                    temp_links[1].attrs['href']])


    for w in weight_classes_raw:
        temp_wc = w.find_all('p')
        weight_class_list.append(temp_wc[0].get_text().strip())

    # Insert fighters into dataframe
    for i in range(len(red_fighter_list)):
        if did_red_lose_list[i]:
            df_temp = pd.DataFrame({'RedFighter': blue_fighter_list[i][0],
                            'BlueFighter': red_fighter_list[i][0]},
                            index=[i]) 
        else:
            df_temp = pd.DataFrame({'RedFighter': red_fighter_list[i][0],
                            'BlueFighter': blue_fighter_list[i][0]},
                            index=[i]) 
            

        df = pd.concat([df, df_temp])
    

    # Get date and location

    date_raw = bs.find_all('li', {'class':'b-list__box-list-item'})
    child_count=0
    for dr in date_raw:
        temp_count=0
        for child in dr.children:
            if ((temp_count == 2) & (child_count == 0)):
                raw_date = (child.string.strip())
            if ((temp_count == 2) & (child_count == 1)):
                location = (child.string.strip())
                
            temp_count = temp_count+1

        child_count = child_count+1


    formatted_date = datetime.strptime(raw_date, "%B %d, %Y")
    date_datetime = formatted_date

    #The pound sign removes the leading 0.
    formatted_date=(formatted_date.strftime("%m/%e/%Y"))
    df['Date'] = formatted_date
    df['Location'] = location

    split_location = location.split(',')
    country = split_location[len(split_location)-1]
    country=country.strip()
    df['Country'] = country

    df['WeightClass']=weight_class_list



    # Determine if it is a title fight

    number_of_fights = len(weight_class_list)
    title_fight_list = []
    title_fight_raw = bs.find_all('tr', {'class':'b-fight-details__table-row'})
    skip_row = True
    for f in title_fight_raw:
        if skip_row:
            skip_row = False
        else:
            f = str(f)
            if f.find('belt.png') > -1:
                title_fight_list.append(True)
            else:
                title_fight_list.append(False)
    df['TitleBout'] = title_fight_list

    # Get fight gender

    gender_list = []
    for wc in weight_class_list:
        if wc.split(' ')[0] == "Women's":
            gender_list.append('FEMALE')
        else:
            gender_list.append('MALE')

    df['Gender'] = gender_list


    # Get # of rounds
    
    round_list = []
    for z in range(number_of_fights):
        if(title_fight_list[z]==True):
            round_list.append(5)
        else:
            round_list.append(3)
            
    round_list[0] = 5

    df['NumberOfRounds'] = round_list

    # Get finish and details

    if is_most_recent:
        finish_list = []
        finish_details_list = []

        temp_list = bs.find_all('td', {'class':'b-fight-details__table-col l-page_align_left'})


        count = 0
        for t in temp_list:
            if (count+1) % 3 == 0:
                #There are 2 paragraphs here.  One with the finish.  The other with the 
                temp_finish_list = t.find_all('p')
                finish_list.append(temp_finish_list[0].get_text().strip())
                finish_details_list.append(temp_finish_list[1].get_text().strip())
            count = count+1

        finish_round_list = []
        time_list = []
        
        temp_list = bs.find_all('td', {'class':'b-fight-details__table-col'})
        
        count = 0
        for t in temp_list:
        
            if (count) % 10 == 8:
                #There are 2 paragraphs here.  One with the finish.  The other with the 
                finish_round_list.append(t.get_text().strip())
                #finish_details_list.append(temp_finish_list[1].get_text().strip())
            elif (count) % 10 == 9:
                time_list.append(t.get_text().strip())
            count = count+1

    # Get fighter stats

    red_count = 0
    for f in red_fighter_list:
        
        fighter_html = get_text_helper(f[1], scraper_session)
        bs = BeautifulSoup(fighter_html, 'html.parser')
        with open(os.path.join(current_script_dir, f'fighter_pages/r{red_count}.html'), "w", encoding='utf-8') as file:
            file.write(str(bs))
    

        red_count+=1

    blue_count = 0
    for f in blue_fighter_list:
        
        fighter_html = get_text_helper(f[1], scraper_session)
        bs = BeautifulSoup(fighter_html, 'html.parser')
        with open(os.path.join(current_script_dir, f'fighter_pages/b{blue_count}.html'), "w", encoding='utf-8') as file:
            file.write(str(bs))
    

        blue_count+=1


    #Find the current lose and win streaks
    blue_fighter_win_streak = []
    blue_fighter_lose_streak = []
    red_fighter_win_streak = []
    red_fighter_lose_streak = []
    blue_draw_list = []
    red_draw_list = []
    blue_strike_list = []
    red_strike_list = []
    blue_strike_acc_list = []
    red_strike_acc_list = []
    sub_list = []
    td_list = []
    red_sub_list = []
    red_td_list = []
    td_acc_list = []
    red_td_acc_list = []
    red_fighter_longest_win_streak = []
    blue_fighter_longest_win_streak = []
    blue_total_losses = []
    red_total_losses = []
    blue_total_rounds = []
    red_total_rounds = []
    blue_title_bouts = []
    red_title_bouts = []
    blue_total_maj_dec = []
    red_total_maj_dec = []
    blue_total_split_dec = []
    red_total_split_dec = []
    blue_total_un_dec = []
    red_total_un_dec = []
    blue_total_ko = []
    red_total_ko = []
    blue_total_sub = []
    red_total_sub = []
    blue_total_wins = []
    red_total_wins = []
    stance_list = []
    height_list = []
    reach_list = []
    weight_list = []
    red_stance_list = []
    red_height_list = []
    red_reach_list = []
    red_weight_list = []
    blue_age_list = []
    red_age_list = []

    z = 0


    for z in range(number_of_fights):

        if(did_red_lose_list[z]):
            b_fighter_file=open(os.path.join(current_script_dir, f'fighter_pages/r{z}.html'), "r")
        else:
            b_fighter_file=open(os.path.join(current_script_dir, f'fighter_pages/b{z}.html'), "r")
            
        blue_soup=BeautifulSoup(b_fighter_file.read(), 'html.parser')
        
        
        
        
        blue_results_raw = blue_soup.find_all('i',{'class':'b-flag__text'})
        blue_rounds_raw = blue_soup.find_all('p', {'class':'b-fight-details__table-text'})
        blue_rounds_raw = blue_soup.find_all('tr', {'class':'b-fight-details__table-row'})
        blue_round_count = 0
        for row_temp in blue_rounds_raw:
            pos_dates = row_temp.find_all('p', {'class': 'b-fight-details__table-text'})
            if len(pos_dates) > 16:
                pos_date = (pos_dates[12].get_text().strip())
                event_date_parsed = parse(formatted_date)
                fight_date_parsed = parse(pos_date)
                if fight_date_parsed <= event_date_parsed:
                    blue_round_count = blue_round_count + int(pos_dates[15].get_text().strip())

        
        blue_total_rounds.append(blue_round_count)
        dates_list = []
        dates_list_red = []
        blue_fight_dates_raw = blue_soup.find_all('tr', {'class':'b-fight-details__table-row'})
        for row_temp in blue_fight_dates_raw:
            pos_dates = row_temp.find_all('p', {'class': 'b-fight-details__table-text'})
            if len(pos_dates) > 16:
                dates_list.append(pos_dates[12].get_text().strip())

        title_bout_count = 0
        
        title_bout_count = str(blue_soup).count('belt.png')
        if(df.iloc[z]['TitleBout']):
            title_bout_count -= 1
        blue_title_bouts.append(title_bout_count)
            

        # Determine win type
        temp_count = 0
        for b in blue_rounds_raw:
            temp_count+=1
        
        temp_count=0
        dec_maj_count = 0
        dec_split_count = 0
        dec_un_count = 0
        ko_count = 0
        sub_count = 0
        win_flag = False #Set to true when we have a win

        for row_temp in blue_rounds_raw:
            cols_method = row_temp.find_all('p', {'class': 'b-fight-details__table-text'})
            if len(cols_method) > 16:
                pos_date = (cols_method[12].get_text().strip())
                event_date_parsed = parse(formatted_date)
                fight_date_parsed = parse(pos_date)
                if fight_date_parsed <= event_date_parsed:


                    b = (cols_method[13])
                    pos_flag = (cols_method[0].get_text().strip())
                    if(pos_flag) == 'win':
                        win_flag = True
                    else:
                        win_flag = False
                #Now we are going to look at the win_flag.  If it's
                #true we can tally the method
                    if (win_flag == True):
                        if(b.get_text().strip())=='M-DEC':
                            dec_maj_count += 1
                        elif(b.get_text().strip())=='S-DEC':
                            dec_split_count +=1
                        elif(b.get_text().strip())=='U-DEC':
                            dec_un_count += 1
                        elif(b.get_text().strip())=='KO/TKO':
                            ko_count += 1
                        elif(b.get_text().strip())=='SUB':
                            sub_count += 1
                        
            temp_count+=1
        
        blue_total_maj_dec.append(dec_maj_count)
        blue_total_split_dec.append(dec_split_count)    
        blue_total_un_dec.append(dec_un_count)
        blue_total_ko.append(ko_count)
        blue_total_sub.append(sub_count)

        # Get win/loss streaks
        win_streak = 0
        lose_streak =0
        draw_count=0
        end_streak = False #Set to true when the streak is over
        longest_win_streak = 0
        temp_win_streak = 0
        total_losses=0
        total_wins=0
        for r in blue_results_raw:
            r=r.get_text()
            if r != 'next':
                d = dates_list.pop(0)
                event_date_parsed = parse(formatted_date)
                fight_date_parsed = parse(d)
                if fight_date_parsed <= event_date_parsed:
                    if r=='draw':
                        draw_count+=1        
                    if end_streak == False:
                        if r=='next': #Usually the first line.  Just skip
                            pass
                        elif r=='win':
                            if (win_streak>0):
                                win_streak+=1
                            elif(win_streak==0 and lose_streak==0):
                                win_streak+=1
                            else:
                                end_streak = True
                        elif r=='loss':
                            if (lose_streak>0):
                                lose_streak+=1
                            elif(win_streak==0 and lose_streak==0):
                                lose_streak+=1
                            else:
                                end_streak=True
                    b = r
                    if b=='draw':
                        if temp_win_streak > longest_win_streak:
                            longest_win_streak = temp_win_streak
                        temp_win_streak = 0
                    if b=='win':
                        temp_win_streak += 1
                        total_wins+=1
                    elif b=='loss':
                        temp_win_streak = 0
                        total_losses+=1
                    if temp_win_streak > longest_win_streak:
                        longest_win_streak = temp_win_streak


        blue_fighter_win_streak.append(win_streak)
        blue_fighter_lose_streak.append(lose_streak)
        blue_draw_list.append(draw_count)
        blue_fighter_longest_win_streak.append(longest_win_streak)
        blue_total_losses.append(total_losses)
        blue_total_wins.append(total_wins)
        if did_red_lose_list[z]:
            r_fighter_file=open(os.path.join(current_script_dir, f'fighter_pages/b{z}.html'), "r")
        else:
            r_fighter_file=open(os.path.join(current_script_dir, f'fighter_pages/r{z}.html'), "r")
            
        red_soup=BeautifulSoup(r_fighter_file.read(), 'html.parser')
        red_results_raw = red_soup.find_all('i',{'class':'b-flag__text'})
        red_rounds_raw = red_soup.find_all('p', {'class':'b-fight-details__table-text'})
    
        # Get total rounds fought
        red_rounds_raw = red_soup.find_all('tr', {'class':'b-fight-details__table-row'})
        red_round_count = 0
        for row_temp in red_rounds_raw:
            pos_dates = row_temp.find_all('p', {'class': 'b-fight-details__table-text'})
            if len(pos_dates) > 16:
                pos_date = (pos_dates[12].get_text().strip())
                event_date_parsed = parse(formatted_date)
                fight_date_parsed = parse(pos_date)
                if fight_date_parsed <= event_date_parsed:
                    red_round_count = red_round_count + int(pos_dates[15].get_text().strip())

        
        red_total_rounds.append(red_round_count)

        red_fight_dates_raw = red_soup.find_all('tr', {'class':'b-fight-details__table-row'})
        for row_temp in red_fight_dates_raw:
            pos_dates = row_temp.find_all('p', {'class': 'b-fight-details__table-text'})
            if len(pos_dates) > 16:
                dates_list_red.append(pos_dates[12].get_text().strip())

        

        title_bout_count = 0
        
        title_bout_count = str(red_soup).count('belt.png')
        if(df.iloc[z]['TitleBout']):
            title_bout_count -= 1
        red_title_bouts.append(title_bout_count)    
        
        temp_count = 0
        
        temp_count=0
        dec_maj_count = 0
        dec_split_count = 0
        dec_un_count = 0
        ko_count = 0
        sub_count = 0
        win_flag = False #Set to true when we have a win
        
        for row_temp in red_rounds_raw:
            cols_method = row_temp.find_all('p', {'class': 'b-fight-details__table-text'})
            if len(cols_method) > 16:
                pos_date = (cols_method[12].get_text().strip())
                event_date_parsed = parse(formatted_date)
                fight_date_parsed = parse(pos_date)
                if fight_date_parsed <= event_date_parsed:


                    b = (cols_method[13])
                    pos_flag = (cols_method[0].get_text().strip())
                    if(pos_flag) == 'win':
                        win_flag = True
                    else:
                        win_flag = False
                    
                    if (win_flag == True):
                        if(b.get_text().strip())=='M-DEC':
                            dec_maj_count += 1
                        elif(b.get_text().strip())=='S-DEC':
                            dec_split_count +=1
                        elif(b.get_text().strip())=='U-DEC':
                            dec_un_count += 1
                        elif(b.get_text().strip())=='KO/TKO':
                            ko_count += 1
                        elif(b.get_text().strip())=='SUB':
                            sub_count += 1
                        
            temp_count+=1
        
        red_total_maj_dec.append(dec_maj_count)
        red_total_split_dec.append(dec_split_count)    
        red_total_un_dec.append(dec_un_count)
        red_total_ko.append(ko_count)
        red_total_sub.append(sub_count)

        win_streak = 0
        lose_streak =0
        draw_count=0
        longest_win_streak = 0
        temp_win_streak = 0
        total_losses = 0 
        total_wins = 0
        end_streak = False #Set to true when the streak is over
        for r in red_results_raw:
            r=r.get_text()
            if r != 'next':
                d = dates_list_red.pop(0)
                event_date_parsed = parse(formatted_date)
                fight_date_parsed = parse(d)
                if fight_date_parsed <= event_date_parsed:
                    if r=='draw':
                        draw_count+=1        
                    if end_streak == False:
                        if r=='next': #Usually the first line.  Just skip
                            pass
                        elif r=='win':
                            if (win_streak>0):
                                win_streak+=1
                            elif(win_streak==0 and lose_streak==0):
                                win_streak+=1
                            else:
                                end_streak = True
                        elif r=='loss':
                            if (lose_streak>0):
                                lose_streak+=1
                            elif(win_streak==0 and lose_streak==0):
                                lose_streak+=1
                            else:
                                end_streak=True
                    b = r
                    if b=='draw':
                        if temp_win_streak > longest_win_streak:
                            longest_win_streak = temp_win_streak
                        temp_win_streak = 0
                    if b=='win':
                        temp_win_streak += 1
                        total_wins+=1
                    elif b=='loss':
                        temp_win_streak = 0
                        total_losses+=1
                    if temp_win_streak > longest_win_streak:
                        longest_win_streak = temp_win_streak
                        
        red_fighter_win_streak.append(win_streak)
        red_fighter_lose_streak.append(lose_streak)
        red_draw_list.append(draw_count)
        red_fighter_longest_win_streak.append(longest_win_streak)
        red_total_losses.append(total_losses)
        red_total_wins.append(total_wins)

        blue_strikes_raw = blue_soup.find_all('li',
                                {'class':'b-list__box-list-item b-list__box-list-item_type_block'})

        red_strikes_raw = red_soup.find_all('li',
                                {'class':'b-list__box-list-item b-list__box-list-item_type_block'})

        s_count = 0
        for s in blue_strikes_raw:
            if s_count == 5:
                blue_strikes = str(s)
                blue_strikes = blue_strikes.split('</i>')
                blue_strikes = blue_strikes[1]
                blue_strikes = blue_strikes[:-5]
                blue_strikes=blue_strikes.strip()
                blue_strike_list.append(blue_strikes)
            if s_count == 6:
                blue_str_acc = str(s)
                blue_str_acc = blue_str_acc.split('</i>')
                blue_str_acc = blue_str_acc[1]
                blue_str_acc = blue_str_acc[:-5]
                blue_str_acc=blue_str_acc.strip()
                blue_strike_acc_list.append('.'+blue_str_acc[:-1])
            else:

                isolate_stat = str(s)
                isolate_stat = isolate_stat.split('</i>')
                isolate_stat = isolate_stat[1]
                isolate_stat = isolate_stat[:-5]
                isolate_stat = isolate_stat.strip()
                if s_count == 13:
                    sub_list.append(isolate_stat)
                if s_count == 10:
                    td_list.append(isolate_stat)
                if s_count == 11:   #td_accuracy
                    #We need to remove the percent sign
                    isolate_stat = isolate_stat[:-1]
                    #We need to convert to decimal
                    isolate_stat = float(isolate_stat) / 100
                    td_acc_list.append(isolate_stat)
                if s_count ==3:
                    #Stance
                    stance_list.append(isolate_stat)
                if s_count == 0:
                    #Height
                    height_in_cm = parse_height_cm(isolate_stat)
                    height_list.append(height_in_cm)
                if s_count == 2:
                    #Reach
                    isolate_stat = isolate_stat.replace('"', '')
                    if isolate_stat == ('--'):
                        reach_in_cm = height_in_cm
                    else:
                        reach_in_cm = int(isolate_stat) * 2.54

                    reach_list.append(reach_in_cm)
                if s_count == 1:
                    isolate_stat = isolate_stat.replace(" lbs.", '')
                    weight_list.append(isolate_stat)
                if s_count == 4:
                    #Age

                    if isolate_stat == '--':
                        age = 30
                    else:
                        birth_date = datetime.strptime(isolate_stat, "%b %d, %Y")
                        age = date_datetime.year - birth_date.year - ((date_datetime.month, date_datetime.day) < (birth_date.month, birth_date.day))
                    
                    blue_age_list.append(age)

            s_count+=1

        s_count = 0
        for s in red_strikes_raw:
            if s_count == 5:
                red_strikes = str(s)
                red_strikes = red_strikes.split('</i>')
                red_strikes = red_strikes[1]
                #There is a tag at the end we need to strip
                red_strikes = red_strikes[:-5]
                red_strikes=red_strikes.strip()
                red_strike_list.append(red_strikes)
            if s_count == 6:
                red_str_acc = str(s)
                red_str_acc = red_str_acc.split('</i>')
                red_str_acc = red_str_acc[1]
                #There is a tag at the end we need to strip
                red_str_acc = red_str_acc[:-5]
                red_str_acc=red_str_acc.strip()
                red_strike_acc_list.append('.'+red_str_acc[:-1])
            else:
                #I think we can get the value without caring too
                #much what it is..... This should save some coding
                isolate_stat = str(s)
                isolate_stat = isolate_stat.split('</i>')
                isolate_stat = isolate_stat[1]
                isolate_stat = isolate_stat[:-5]
                isolate_stat = isolate_stat.strip()
                if s_count == 13:
                    red_sub_list.append(isolate_stat)
                if s_count == 10:
                    red_td_list.append(isolate_stat)
                if s_count == 11:   #td_accuracy
                    #We need to remove the percent sign
                    isolate_stat = isolate_stat[:-1]
                    #We need to convert to decimal
                    isolate_stat = float(isolate_stat) / 100
                    red_td_acc_list.append(isolate_stat)
                if s_count ==3:
                    #Stance
                    red_stance_list.append(isolate_stat)
                if s_count == 0:
                    height_in_cm = parse_height_cm(isolate_stat)

                    red_height_list.append(height_in_cm)
                if s_count == 2:
                    #Reach
                    isolate_stat = isolate_stat.replace('"', '')
                    if isolate_stat == '--':
                        reach_in_cm = height_in_cm
                    else:
                        reach_in_cm = int(isolate_stat) * 2.54
                    red_reach_list.append(reach_in_cm)
                if s_count == 1:
                    #weight
                    isolate_stat = isolate_stat.replace(" lbs.", '')
                    red_weight_list.append(isolate_stat)
                if s_count == 4:
                    #Age
                    if isolate_stat == '--':
                        age = 30
                    else:
                        birth_date = datetime.strptime(isolate_stat, "%b %d, %Y")
                        age = date_datetime.year - birth_date.year - ((date_datetime.month, date_datetime.day) < (birth_date.month, birth_date.day))
                    red_age_list.append(age)


            s_count+=1

    # Add all scraped info back to dataframe

    if (is_most_recent):
        df['Finish'] =  finish_list
        df['FinishDetails'] = finish_details_list
        df['FinishRound'] = finish_round_list
        df['FinishRoundTime'] = time_list
        
        def get_fight_time_secs(r, t):
            r = int(r)
            if r== '' or t == '':
                return ''
            else:
                calculated_time = 300 * (r-1)
                t_split = str(t).split(':')
                #Check for nan
                if t_split[0] != 'nan':
                    calculated_time = calculated_time + 60 * int(t_split[0]) + int(t_split[1])
            return calculated_time    

        df['TotalFightTimeSecs'] = df.apply(lambda x: get_fight_time_secs(x['FinishRound'], x['FinishRoundTime']), axis=1)
        
    # Store detailed totals by fighter name, never by page position.  The
    # historical scraper may reorder corners, so positional assignment can
    # silently attach one fighter's stats to the other fighter.
    for corner in ("Red", "Blue"):
        for field in (
            "MatchSigStr", "MatchSigStrAttempted", "MatchTotalStr",
            "MatchTotalStrAttempted", "MatchTD", "MatchTDAttempted",
            "MatchSubAtt", "MatchKD", "MatchControlTime", "MatchFightTime",
        ):
            df[f"{corner}{field}"] = df[f"{corner}Fighter"].map(
                lambda name, field=field: fight_totals_by_fighter.get(name, {}).get(field)
            )

    # Both fighters' detail records describe the same bout duration; persist
    # it in the shared ufc_master column used by point-in-time features.
    df["MatchFightTime"] = df["RedMatchFightTime"].combine_first(df["BlueMatchFightTime"])

    df['Winner'] = winner_list
    df['BlueCurrentWinStreak'] = blue_fighter_win_streak
    df['BlueCurrentLoseStreak'] = blue_fighter_lose_streak
    df['RedCurrentWinStreak'] = red_fighter_win_streak
    df['RedCurrentLoseStreak'] = red_fighter_lose_streak
    df['RedLongestWinStreak'] = red_fighter_longest_win_streak
    df['BlueLongestWinStreak'] = blue_fighter_longest_win_streak
    df['BlueLosses'] = blue_total_losses
    df['RedLosses'] = red_total_losses
    df['BlueTotalRoundsFought'] = blue_total_rounds
    df['RedTotalRoundsFought'] = red_total_rounds
    df['BlueTotalTitleBouts'] = blue_title_bouts
    df['RedTotalTitleBouts'] = red_title_bouts
    df['BlueWinsByDecisionMajority'] = blue_total_maj_dec
    df['BlueWinsByDecisionSplit'] = blue_total_split_dec
    df['BlueWinsByDecisionUnanimous'] = blue_total_un_dec
    df['BlueWinsByKO'] = blue_total_ko
    df['BlueWinsBySubmission'] = blue_total_sub
    df['BlueWinsByTKODoctorStoppage'] = 0
    df['BlueWins'] = blue_total_wins
    df['RedWins'] = red_total_wins
    df['RedWinsByDecisionMajority'] = red_total_maj_dec
    df['RedWinsByDecisionSplit'] = red_total_split_dec
    df['RedWinsByDecisionUnanimous'] = red_total_un_dec
    df['RedWinsByKO'] = red_total_ko
    df['RedWinsBySubmission'] = red_total_sub
    df['RedWinsByTKODoctorStoppage'] = 0

    df['BlueReachCms'] = reach_list
    df['BlueWeightLbs'] = weight_list
    df['RedReachCms'] = red_reach_list
    df['RedWeightLbs'] = red_weight_list

    #Draws
    df['RedDraws'] = red_draw_list
    df['BlueDraws'] = blue_draw_list
    df['BlueAvgSigStrLanded'] = blue_strike_list
    df['RedAvgSigStrLanded'] = red_strike_list
    df['BlueAvgSigStrPct'] = blue_strike_acc_list
    df['RedAvgSigStrPct'] = red_strike_acc_list
    df['BlueAvgSubAtt'] = sub_list
    df['BlueAvgTDLanded'] = td_list
    df['RedAvgSubAtt'] = red_sub_list
    df['RedAvgTDLanded'] = red_td_list

    df['BlueAvgTDPct'] = td_acc_list
    df['RedAvgTDPct'] = red_td_acc_list

    df['BlueStance'] = stance_list
    df['BlueHeightCms'] = height_list
    df['RedStance'] = red_stance_list
    df['RedHeightCms'] = red_height_list

    df['BlueAge'] = blue_age_list
    df['RedAge'] = red_age_list

    #Differences!!!
    df['WinStreakDif'] = df['BlueCurrentWinStreak'] - df['RedCurrentWinStreak']
    df['LoseStreakDif'] = df['BlueCurrentLoseStreak'] - df['RedCurrentLoseStreak']
    df['LongestWinStreakDif'] = df['BlueLongestWinStreak'] - df['RedLongestWinStreak']
    df['WinDif'] = df['BlueWins'] - df['RedWins']
    df['LossDif'] = df['BlueLosses'] - df['RedLosses']
    df['TotalRoundDif'] = df['BlueTotalRoundsFought'] - df['RedTotalRoundsFought']
    df['TotalTitleBoutDif'] = df['BlueTotalTitleBouts'] - df['RedTotalTitleBouts']
    df['KODif'] = df['BlueWinsByKO'] - df['RedWinsByKO']
    df['SubDif'] = df['BlueWinsBySubmission'] - df['RedWinsBySubmission']
    df['HeightDif'] = df['BlueHeightCms'] - df['RedHeightCms']
    df['ReachDif'] = df['BlueReachCms'] - df['RedReachCms']
    df['SigStrDif'] = df['BlueAvgSigStrLanded'].astype(float) - df['RedAvgSigStrLanded'].astype(float)
    df['AvgSubAttDif'] = df['BlueAvgSubAtt'].astype(float) - df['RedAvgSubAtt'].astype(float)
    df['AvgTDDif'] = df['BlueAvgTDLanded'].astype(float) - df['RedAvgTDLanded'].astype(float)
    df['EmptyArena'] = 1
    df['AgeDif'] = df['BlueAge'] - df['RedAge']

    red_count = 0
    for f in red_fighter_list:
        
        fighter_html = get_text_helper(f[1], scraper_session)
        bs = BeautifulSoup(fighter_html, 'html.parser')
        with open(os.path.join(current_script_dir, f'fighter_pages/r{red_count}.html'), "w", encoding='utf-8') as file:
            file.write("")
    

        red_count+=1

    blue_count = 0
    for f in blue_fighter_list:
        
        fighter_html = get_text_helper(f[1], scraper_session)
        bs = BeautifulSoup(fighter_html, 'html.parser')
        with open(os.path.join(current_script_dir, f'fighter_pages/b{blue_count}.html'), "w", encoding='utf-8') as file:
            file.write("")
    

        blue_count+=1

    
    # Create and store fight tag and result per fight
    months = {"1": "Jan", "2": "Feb", "3": "Mar", "4": "Apr", "5": "May", "6": "Jun", "7": "Jul", "8": "Aug",
              "9": "Sep", "10": "Oct", "11": "Nov", "12": "Dec"}

    date = df["Date"][0].split("/")
    date = [val.replace(" ", "0") for val in date]
    

    df["FightTag"] = ""
    df["Result"] = 0

    for i, row in df.iterrows():
        red_tag = normalize_fighter_tag(df.at[i, "RedFighter"])
        blue_tag = normalize_fighter_tag(df.at[i, "BlueFighter"])

        df.at[i, "FightTag"] = months[str(int(date[0]))] + "_" + date[1] + "_" + date[2][2:] + "_" + red_tag + "_" + blue_tag


        if row["Winner"] == "Red":
            if row["Finish"] == "KO/TKO":
                df.at[i, "Result"] = 1
            elif row["Finish"] == "SUB":
                df.at[i, "Result"] = 2
            else:
                df.at[i, "Result"] = 3
        elif row["Winner"] == "Blue":
            if row["Finish"] == "KO/TKO":
                df.at[i, "Result"] = 4
            elif row["Finish"] == "SUB":
                df.at[i, "Result"] = 5
            else:
                df.at[i, "Result"] = 6
        else:
            df.at[i, "Result"] = 7

    
    # Update Types
    df["BlueAvgSigStrLanded"] = df["BlueAvgSigStrLanded"].astype(float)
    df["BlueAvgSigStrPct"] = df["BlueAvgSigStrPct"].astype(float)
    df["BlueAvgSubAtt"] = df["BlueAvgSubAtt"].astype(float)
    df["BlueAvgTDLanded"] = df["BlueAvgTDLanded"].astype(float)
    df["BlueAvgSigStrLanded"] = df["BlueAvgSigStrLanded"].astype(float)
    df["BlueWeightLbs"] = df["BlueWeightLbs"].astype(float)
    df["BlueMatchSigStr"] = df["BlueMatchSigStr"].astype(float)
    df["BlueMatchTD"] = df["BlueMatchTD"].astype(float)
    df["BlueMatchSubAtt"] = df["BlueMatchSubAtt"].astype(float)
    df["RedAvgSigStrLanded"] = df["RedAvgSigStrLanded"].astype(float)
    df["RedAvgSigStrPct"] = df["RedAvgSigStrPct"].astype(float)
    df["RedAvgSubAtt"] = df["RedAvgSubAtt"].astype(float)
    df["RedAvgTDLanded"] = df["RedAvgTDLanded"].astype(float)
    df["RedAvgSigStrLanded"] = df["RedAvgSigStrLanded"].astype(float)
    df["RedWeightLbs"] = df["RedWeightLbs"].astype(float)
    df["RedMatchSigStr"] = df["RedMatchSigStr"].astype(float)
    df["RedMatchTD"] = df["RedMatchTD"].astype(float)
    df["RedMatchSubAtt"] = df["RedMatchSubAtt"].astype(float)



    df["MatchFightTime"] = df["MatchFightTime"].astype(float)

    print("Scraped data from most recent event")


    # Push scraped data to Postgres (ufc_master table)

    records = df.to_dict(orient="records")
    db.upsert_records("ufc_master", "FightTag", records)
    print(f"Uploaded {len(records)} recent fights to ufc_master table\n\n")

    return df


def clean_up_data():
    """Rebuild canonical historical features and current fighter snapshots."""
    print("Rebuilding point-in-time features...")
    feature_frame, fighter_frame, legacy_tags = rebuild_canonical_state(apply=True)
    print(
        f"Rebuilt {len(feature_frame)} fight snapshots and "
        f"{len(fighter_frame)} current fighter states; "
        f"retained legacy fighters={len(legacy_tags)}\n\n"
    )
    return fighter_frame


def scrape_upcoming_fights():
    # Scrape upcoming fights from UFC stats website
    scraper_session = requests.Session()
    scraper_session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    })
    html = get_text_helper('http://ufcstats.com/statistics/events/upcoming', scraper_session)

    bs = BeautifulSoup(html, "html.parser")
    rows = bs.find_all("a", href=True)
    url = ""

    for row in rows:
        href = row['href']

        if "event-details" in href:
            url = href
            break

    if not url:
        print("No upcoming fights found")
        return None, None


    html = get_text_helper(url, scraper_session)
    bs = BeautifulSoup(html, "html.parser")
    rows = bs.find_all("a")

    i_rows = bs.find_all("li")

    
    red_fighters = []
    blue_fighters = []
    red_tags = []
    blue_tags = []
    key = ""
    i = 0

    # Get date
    for r in i_rows:
        text = r.text.split()
        if text[0] == "Date:":
            key = text[1][:3] + "_" + text[2][:-1] + "_" + text[3][2:]

    # Get list of fighters
    for row in rows:
        if row.has_attr("class"):
            if row["class"][0] == "b-link" and row.get('href', None):
                if i % 2 == 0:
                    red_fighters.append(row.text.strip())
                    red_tags.append(normalize_fighter_tag(row.text))
                else:
                    blue_fighters.append(row.text.strip())
                    blue_tags.append(normalize_fighter_tag(row.text))
                i += 1

    df = pd.DataFrame(columns=["RedFighter", "BlueFighter"])

    df["RedFighter"] = red_fighters
    df["BlueFighter"] = blue_fighters
    df["red_tag"] = red_tags
    df["blue_tag"] = blue_tags

    # The event-detail table exposes the same matchup context as completed
    # events. Keep it with each upcoming row so pit-v3 sees title/round/division
    # context at serving time instead of silently defaulting every bout to a
    # non-title three-round fight.
    context_cells = bs.find_all(
        "td", {"class": "b-fight-details__table-col l-page_align_left"}
    )
    weight_classes = []
    for index, cell in enumerate(context_cells):
        if index % 3 == 1:
            texts = cell.find_all("p")
            weight_classes.append(texts[0].get_text(strip=True) if texts else "Unknown")

    title_bouts = []
    fight_rows = bs.find_all("tr", {"class": "b-fight-details__table-row"})
    for index, fight_row in enumerate(fight_rows):
        if index == 0:
            continue
        title_bouts.append("belt.png" in str(fight_row))

    count = len(df)
    if len(weight_classes) != count:
        weight_classes = (weight_classes + ["Unknown"] * count)[:count]
    if len(title_bouts) != count:
        title_bouts = (title_bouts + [False] * count)[:count]
    df["WeightClass"] = weight_classes
    df["TitleBout"] = title_bouts
    # UFCStats cards are five rounds for title bouts and the main event, and
    # three rounds otherwise. This mirrors the historical scraper's context.
    df["NumberOfRounds"] = [
        5 if title_bouts[index] or index == 0 else 3 for index in range(count)
    ]


    return df, key


def predict_fight(
    red_tag, blue_tag, event_date=None, title_bout=False,
    number_of_rounds=3, weight_class=None
):
    # Predict a fight between two fighters

    time.sleep(1)

    payload = {
        "red_fighter": red_tag,
        "blue_fighter": blue_tag
    }
    if event_date:
        payload["event_date"] = event_date
    payload["title_bout"] = bool(title_bout)
    payload["number_of_rounds"] = int(number_of_rounds or 3)
    if weight_class:
        payload["weight_class"] = weight_class

    response = requests.post("https://ufc-predictions-685306641609.us-central1.run.app/predict", json=payload)
    response.raise_for_status()

    return response.json()


def _event_date_iso(date_key):
    try:
        return datetime.strptime(date_key, "%b_%d_%y").date().isoformat()
    except (TypeError, ValueError):
        return None


def predict_upcoming_fights(upcoming_df, date_key):
    # Predict all upcoming fights, store predictions in DB

    print("Predicting upcoming fights...")

    # Prepare fight predictions
    data = {
        "fight_id":[],
        "fight_number":[],
        "red_fighter":[],
        "blue_fighter":[],
        "red_tag":[],
        "blue_tag":[],
        "red_ko":[],
        "blue_ko":[],
        "red_sub":[],
        "blue_sub":[],
        "red_dec":[],
        "blue_dec":[],
        "red_win":[],
        "blue_win":[],
    }

    # Predict each matchup
    for i, row in upcoming_df.iterrows():
        try:
            results = predict_fight(
                row["red_tag"], row["blue_tag"], _event_date_iso(date_key),
                row.get("TitleBout", False), row.get("NumberOfRounds", 3),
                row.get("WeightClass"),
            )
            data["fight_id"].append(f"{date_key}_{row['red_tag']}_{row['blue_tag']}")
            data["fight_number"].append(i + 1)
            data["red_fighter"].append(row["RedFighter"])
            data["blue_fighter"].append(row["BlueFighter"])
            data["red_ko"].append(results["red_ko"])
            data["red_sub"].append(results["red_sub"])
            data["red_dec"].append(results["red_dec"])
            data["blue_ko"].append(results["blue_ko"])
            data["blue_sub"].append(results["blue_sub"])
            data["blue_dec"].append(results["blue_dec"])
            data["red_tag"].append(row["red_tag"])
            data["blue_tag"].append(row["blue_tag"])
            data["red_win"].append(results["red_ko"] + results["red_sub"] + results["red_dec"])
            data["blue_win"].append(results["blue_ko"] + results["blue_sub"] + results["blue_dec"])

            print(f"Prediction made for {row['RedFighter']} v {row['BlueFighter']}\n")
        except Exception as e:
            print(f"{row['RedFighter']} v {row['BlueFighter']} failed - {e}\n")

    df = pd.DataFrame(data)

    # Push predictions to DB (upcoming JSONB table)
    records = df.to_dict(orient="records")

    for record in records:
        doc_id = str(record.get('fight_id'))
        db.upsert_json_doc("upcoming", doc_id, record)

    print("Upcoming fight predictions uploaded to database\n\n")


def update_prev_predictions(event_df):
    # Update previous predictions with actual results

    print("Updating previous predictions...")

    for doc_id, data in db.read_json_docs("upcoming"):
        fight_id = data.get("fight_id")

        if fight_id:
            match = event_df[event_df["FightTag"] == fight_id]

            # Older upcoming predictions stripped Jr/Sr suffixes while the
            # completed-event tag retained them. Match by the stored red/blue
            # fighter tags as a compatibility fallback for those documents.
            if match.empty:
                match = _match_event_by_fighters(event_df, data)

            if not match.empty:
                print(f"Found matching fight: {fight_id}")
                actual_result = match.iloc[0]

                data["result"] = int(actual_result["Result"])
                db.upsert_json_doc("previous", doc_id, data)
                print(f"Moved {fight_id} to previous collection")
                # Remove only predictions that were successfully archived.
                db.delete_doc("upcoming", doc_id)
                print(f"Deleted {fight_id} from upcoming collection")

    print("Previous predictions updated\n\n")


def _tag_without_jr_sr(tag):
    normalized = normalize_fighter_tag(str(tag or "").replace("_", " "))
    parts = normalized.split("_")
    if parts and parts[-1].rstrip(".") in {"jr", "sr"}:
        return "_".join(parts[:-1])
    return normalized


def _match_event_by_fighters(event_df, prediction):
    """Match a prediction to a completed bout using its fighter pair."""
    red_tag = prediction.get("red_tag")
    blue_tag = prediction.get("blue_tag")
    if not red_tag or not blue_tag:
        return event_df.iloc[0:0]
    if "RedFighter" not in event_df.columns or "BlueFighter" not in event_df.columns:
        return event_df.iloc[0:0]

    wanted_red = _tag_without_jr_sr(red_tag)
    wanted_blue = _tag_without_jr_sr(blue_tag)
    red_matches = event_df["RedFighter"].map(_tag_without_jr_sr) == wanted_red
    blue_matches = event_df["BlueFighter"].map(_tag_without_jr_sr) == wanted_blue
    return event_df[red_matches & blue_matches]


def reconcile_upcoming_predictions(upcoming_df, date_key):
    """Remove predictions for bouts no longer present on the upcoming card."""
    if upcoming_df is None or upcoming_df.empty or not date_key:
        print("Skipping upcoming prediction reconciliation: no current card")
        return

    expected_ids = {
        f"{date_key}_{row['red_tag']}_{row['blue_tag']}"
        for _, row in upcoming_df.iterrows()
    }
    if not expected_ids:
        print("Skipping upcoming prediction reconciliation: no fight IDs")
        return

    for doc_id, data in db.read_json_docs("upcoming"):
        fight_id = data.get("fight_id")
        if fight_id and fight_id not in expected_ids:
            db.delete_doc("upcoming", doc_id)
            print(f"Removed stale/cancelled upcoming prediction: {fight_id}")

if __name__ == "__main__":

    event_df = scrape_previous_fights()
    clean_up_data()
    update_prev_predictions(event_df)

    df, date_key = scrape_upcoming_fights()
    predict_upcoming_fights(df, date_key)
    reconcile_upcoming_predictions(df, date_key)
