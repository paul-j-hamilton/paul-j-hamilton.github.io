#
# This is a Shiny web application. You can run the application by clicking
# the 'Run App' button above.
#
# Find out more about building applications with Shiny here:
#
#    http://shiny.rstudio.com/
#

library(shiny)
library(ggplot2)
library(shinythemes)
library(markdown)

preds = read.csv("spam_test_results.csv")
isSpam = preds$spam == 1
prob = preds$modelProb

color1 = "darkorange3"
color2 = "blue"

# Emails at or above the threshold are flagged as spam
count_flagged = function(cutoffs, group) sapply(cutoffs, function(k) sum(prob[group] >= k))

# The ROC curve: both rates at every threshold that changes a prediction
allCutoffs = c(Inf, sort(unique(prob), decreasing = TRUE))
rocCurve = data.frame(fpr = count_flagged(allCutoffs, !isSpam)/sum(!isSpam),
                      tpr = count_flagged(allCutoffs, isSpam)/sum(isSpam))

# The mistakes made at each threshold on the slider
thresholds = seq(0, 1, 0.01)
falsePos = count_flagged(thresholds, !isSpam)
falseNeg = sum(isSpam) - count_flagged(thresholds, isSpam)

asPercent = function(b) paste0(round(b*100), "%")

plotTheme = theme_bw() +
    theme(plot.title = element_text(size = 18, face = "bold"), plot.subtitle = element_text(size = 13),
          axis.title = element_text(size = 14), axis.text = element_text(size = 12))

# Define UI
ui <- fluidPage(

    theme = shinytheme("cosmo"),

    # Keep the page from stretching on wide screens
    style = "max-width: 1200px;",

    # Application title
    titlePanel("Spam Detection: ROC Curve"),

    # First row: sliders on the left and text on the right
    fluidRow(
        column(4,
               sliderInput("cutoff", "Model Threshold:", min = 0, max = 1, value = 0.5, step = 0.01, width = "100%"),
               fluidRow(
                   column(6, sliderInput("costFlag", "Cost: real email flagged",
                                         min = 1, max = 10, value = 1, step = 1, ticks = FALSE)),
                   column(6, sliderInput("costMiss", "Cost: spam missed",
                                         min = 1, max = 10, value = 1, step = 1, ticks = FALSE))
               )),
        column(8, includeMarkdown("spam_text.Rmd"))
    ),

    # Second row: scores, confusion matrix and ROC curve
    fluidRow(
        column(4, plotOutput("scorePlot", height = "auto")),
        column(4, plotOutput("cm", height = "auto", hover = hoverOpts(id ="plot_hover"))),
        column(4, plotOutput("distPlot", height = "auto"))
    ),
    fluidRow(column(12, div(style = "min-height: 24px;", uiOutput("test")))),

    # Third row: cost by threshold
    fluidRow(
        column(8, offset = 2, plotOutput("costPlot", height = "auto"))
    )
)

# Define server logic
server <- function(input, output, session) {

    # Set each plot's height from its width, so that its proportions never change
    plot_height <- function(id, ratio) function() {
        width = session$clientData[[paste0("output_", id, "_width")]]
        if (is.null(width) || width == 0) 300 else width * ratio
    }

    # Model scores of real emails and of spam, split at the threshold
    output$scorePlot <- renderPlot({
        breaks = seq(0, 1, 0.05)
        scores = data.frame(prob, type = factor(ifelse(isSpam, "Spam", "Not Spam"), levels = c("Not Spam", "Spam")))
        scores$weight = 1/ifelse(isSpam, sum(isSpam), sum(!isSpam))
        scores$result = ifelse(prob < input$cutoff, "Not flagged", ifelse(isSpam, "Spam flagged", "Real email flagged"))

        ggplot(scores, aes(prob, weight = weight, fill = result)) +
            geom_histogram(breaks = breaks, closed = "left", color = "white") +
            geom_vline(xintercept = input$cutoff, linetype = "dashed") +
            facet_wrap(~type, ncol = 1, scales = "free_y") +
            scale_fill_manual(values = c("Not flagged" = "grey70", "Real email flagged" = color1, "Spam flagged" = color2),
                              guide = "none") +
            scale_y_continuous(labels = asPercent, n.breaks = 4) +
            labs(title = "Model Scores", subtitle = "Colored: flagged as spam", x = "Predicted probability of spam", y = "Share of emails") +
            plotTheme + theme(strip.text = element_text(size = 13))
    }, height = plot_height("scorePlot", 0.85))

    output$cm <- renderPlot({
        types = c("Not Spam", "Spam")
        cells = as.data.frame(table(Prediction = factor(ifelse(prob < input$cutoff, "Not Spam", "Spam"), levels = types),
                                    Reference = factor(ifelse(isSpam, "Spam", "Not Spam"), levels = types)))
        cells$Proportion = cells$Freq/ave(cells$Freq, cells$Reference, FUN = sum)
        cells$color = c("black", color1, "black", color2)

        ggplot(cells, aes(x = Prediction, y = Reference)) +
            geom_tile(color = "black", fill = "white") +
            geom_text(aes(label = paste0(Freq, "\n(", formatC(Proportion*100, format = "f", digits = 1), "%)"), color = color), size = 6) +
            scale_color_identity() +
            scale_y_discrete(limits = rev(types)) +
            labs(title = "Confusion Matrix", subtitle = "Point at a cell to see what it means", x = "Predicted", y = "Actual") +
            plotTheme + theme(axis.text.y = element_text(angle = 90, hjust = 0.5), panel.grid = element_blank())
    }, height = plot_height("cm", 0.85))

    output$test <- renderUI({
        if(!is.null(input$plot_hover)){
            hover=input$plot_hover
            if(hover$x > 1.5 & hover$x < 2.5 & hover$y > 1.5 & hover$y < 2.5){
                HTML("This cell shows the <b>false positive rate</b>, or the proportion of non-spam emails that are incorrectly flagged as spam. This rate is plotted on the x-axis of the ROC curve.")
            } else if(hover$x > 1.5 & hover$x < 2.5 & hover$y > 0.5 & hover$y < 1.5){
                HTML("This cell shows the <b>true positive rate</b>, or the proportion of spam emails that are correctly flagged as spam. This rate is plotted on the y-axis of the ROC curve.")
            } else if(hover$x > 0.5 & hover$x < 1.5 & hover$y > 1.5 & hover$y < 2.5){
                HTML("This cell shows the <b>true negative rate</b>, or the proportion of non-spam emails that are correctly flagged as not spam. This rate is not plotted on the ROC curve.")
            } else if(hover$x > 0.5 & hover$x < 1.5 & hover$y > 0.5 & hover$y < 1.5){
                HTML("This cell shows the <b>false negative rate</b>, or the proportion of spam emails that are incorrectly flagged as not spam. This rate is not plotted on the ROC curve.")
            }
        }
        
        
    })

    output$distPlot <- renderPlot({
        current = data.frame(fpr = mean(prob[!isSpam] >= input$cutoff), tpr = mean(prob[isSpam] >= input$cutoff))

        ggplot(rocCurve, aes(fpr, tpr)) +
            geom_abline(color = "grey70") +
            geom_path(linewidth = 1) +
            geom_segment(data = current, aes(xend = fpr, yend = 0), linetype = "dashed", color = color1) +
            geom_segment(data = current, aes(xend = 0, yend = tpr), linetype = "dashed", color = color2) +
            geom_point(data = current, size = 5) +
            scale_x_continuous(labels = asPercent) + scale_y_continuous(labels = asPercent) +
            labs(title = "ROC Curve", subtitle = paste("Dot: threshold of", input$cutoff),
                 x = "False Positive Rate", y = "True Positive Rate") +
            plotTheme + theme(axis.title.x = element_text(color = color1), axis.text.x = element_text(color = color1),
                              axis.title.y = element_text(color = color2), axis.text.y = element_text(color = color2))
    }, height = plot_height("distPlot", 0.85))

    # Total cost of both kinds of mistake at each threshold
    output$costPlot <- renderPlot({
        costs = data.frame(threshold = thresholds, cost = falsePos*input$costFlag + falseNeg*input$costMiss)
        best = costs[which.min(costs$cost), ]
        current = costs[which.min(abs(thresholds - input$cutoff)), ]

        ggplot(costs, aes(threshold, cost)) +
            geom_vline(xintercept = input$cutoff, linetype = "dashed", color = "grey50") +
            geom_line(linewidth = 1) +
            geom_point(data = best, color = "#1b7f5c", shape = 17, size = 5) +
            geom_point(data = current, size = 5) +
            scale_x_continuous(breaks = seq(0, 1, 0.1)) +
            coord_cartesian(ylim = c(0, 3*sum(isSpam)*input$costMiss)) +
            labs(title = "Cost by Threshold",
                 subtitle = paste0("Your threshold costs ", format(current$cost, big.mark = ","), ". The cheapest (green triangle) is ",
                                   best$threshold, ", which costs ", best$cost, "."),
                 x = "Threshold", y = "Total cost") +
            plotTheme
    }, height = plot_height("costPlot", 0.36))

}

# Run the application
shinyApp(ui = ui, server = server)
